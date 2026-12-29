const revokedSessions = new Map<string, number>();
const REDIS_KEY_PREFIX = 'wri:session:revoked:';
export const REDIS_CONNECT_TIMEOUT_MS = 2000;
export const REDIS_COMMAND_TIMEOUT_MS = 2000;
/** Absolute session lifetime. Keep in sync with ckanext.wri.api_token.session_ttl. */
export const SESSION_MAX_AGE_SECONDS = 12 * 60 * 60;
/** Covers refreshes in flight during logout and NextAuth's JWT clock tolerance. */
export const REVOCATION_GRACE_SECONDS = 60;

export type RedisClient = {
    set: (
        key: string,
        value: string,
        options: { EX: number }
    ) => Promise<unknown>;
    ttl: (key: string) => Promise<number>;
    get?: (key: string) => Promise<string | null>;
    del?: (key: string) => Promise<unknown>;
    destroy?: () => void;
};

let redisClientPromise: Promise<RedisClient | null> | null = null;
let redisClientForTests: RedisClient | null | undefined;

function nowSeconds(): number {
    return Math.floor(Date.now() / 1000);
}

function pruneExpired(): void {
    const now = nowSeconds();
    for (const [sid, expiresAt] of revokedSessions) {
        if (expiresAt <= now) {
            revokedSessions.delete(sid);
        }
    }
}

function redisKey(sid: string): string {
    return `${REDIS_KEY_PREFIX}${sid}`;
}

function ttlSeconds(expiresAt: number): number {
    return Math.max(1, expiresAt - nowSeconds());
}

export function redisConnectionUrl(
    url: string | undefined = process.env.REDIS_URL,
    password: string | undefined = process.env.REDIS_PASSWORD
): string | undefined {
    if (!url) {
        return undefined;
    }
    if (!password) {
        return url;
    }
    try {
        const parsed = new URL(url);
        if (parsed.password) {
            return url;
        }
        // URL.password leaves '%' unchanged, but node-redis decodeURIComponent's
        // the credential. Encode first so passwords such as p%ss stay intact.
        parsed.password = encodeURIComponent(password);
        return parsed.toString();
    } catch {
        return url;
    }
}

export function withRedisTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<never>((_, reject) => {
        timer = setTimeout(() => {
            reject(new Error('Redis timeout'));
        }, ms);
    });
    return Promise.race([promise, timeout]).finally(() => {
        if (timer) {
            clearTimeout(timer);
        }
    });
}

function disposeRedisClient(client: RedisClient | null | undefined): void {
    try {
        client?.destroy?.();
    } catch {
        // Session checks still fall back locally if teardown fails.
    }
}

async function dropRedisClient(): Promise<void> {
    const pending = redisClientPromise;
    redisClientPromise = null;
    if (!pending) {
        return;
    }
    disposeRedisClient(await pending.catch(() => null));
}

async function connectRedis(url: string): Promise<RedisClient> {
    const { createClient } = await import('redis');
    // node-redis retries connect() until reconnectStrategy returns false.
    // The default strategy only caps the delay, so a refused connection
    // would otherwise leave session checks waiting indefinitely.
    const client = createClient({
        url,
        disableOfflineQueue: true,
        commandOptions: {
            timeout: REDIS_COMMAND_TIMEOUT_MS,
            rejectInFlight: true,
        },
        socket: {
            connectTimeout: REDIS_CONNECT_TIMEOUT_MS,
            reconnectStrategy: false,
        },
    });
    client.on('error', (error) => {
        console.error('Session revocation Redis error', error);
    });
    try {
        await withRedisTimeout(client.connect(), REDIS_CONNECT_TIMEOUT_MS + 500);
        return client;
    } catch (error) {
        disposeRedisClient(client);
        throw error;
    }
}

export async function getSessionRedisClient(): Promise<RedisClient | null> {
    if (redisClientForTests !== undefined) {
        return redisClientForTests;
    }
    const url = redisConnectionUrl();
    if (!url) {
        return null;
    }
    if (!redisClientPromise) {
        redisClientPromise = (async () => {
            try {
                return await connectRedis(url);
            } catch (error) {
                console.error(
                    'Failed to connect session revocation Redis',
                    error
                );
                redisClientPromise = null;
                return null;
            }
        })();
    }
    return redisClientPromise;
}

function rememberLocally(sid: string, expiresAt: number): void {
    pruneExpired();
    revokedSessions.set(sid, expiresAt);
}

export async function revokeSession(
    sid: string | undefined,
    expiresAt?: number
): Promise<void> {
    if (!sid) {
        return;
    }
    // NextAuth extends the JWT expiry on refresh without changing sid, so the
    // presented cookie may expire before a refreshed copy of the same session.
    const latestRefreshExpiry =
        nowSeconds() + SESSION_MAX_AGE_SECONDS + REVOCATION_GRACE_SECONDS;
    const expiry =
        typeof expiresAt === 'number' && Number.isFinite(expiresAt)
            ? Math.max(expiresAt, latestRefreshExpiry)
            : latestRefreshExpiry;
    rememberLocally(sid, expiry);

    const redis = await getSessionRedisClient();
    if (!redis) {
        return;
    }
    try {
        await withRedisTimeout(
            redis.set(redisKey(sid), '1', { EX: ttlSeconds(expiry) }),
            REDIS_COMMAND_TIMEOUT_MS
        );
    } catch (error) {
        console.error('Failed to persist session revocation', error);
        await dropRedisClient();
    }
}

export function hasRevocableSessionId(
    sid: unknown
): sid is string {
    return typeof sid === 'string' && sid.length > 0;
}

export async function isSessionRevoked(
    sid: string | undefined
): Promise<boolean> {
    if (!hasRevocableSessionId(sid)) {
        return false;
    }
    pruneExpired();
    const localExpiry = revokedSessions.get(sid);
    if (typeof localExpiry === 'number' && localExpiry > nowSeconds()) {
        return true;
    }

    const redis = await getSessionRedisClient();
    if (!redis) {
        return false;
    }
    try {
        const remaining = await withRedisTimeout(
            redis.ttl(redisKey(sid)),
            REDIS_COMMAND_TIMEOUT_MS
        );
        if (remaining > 0) {
            rememberLocally(sid, nowSeconds() + remaining);
            return true;
        }
        return false;
    } catch (error) {
        console.error('Failed to read session revocation', error);
        await dropRedisClient();
        return false;
    }
}

export function resetSessionRevocationForTests(): void {
    revokedSessions.clear();
    redisClientPromise = null;
    redisClientForTests = undefined;
}

export function setSessionRevocationRedisForTests(
    client: RedisClient | null
): void {
    redisClientForTests = client;
}

export function clearLocalSessionRevocationForTests(): void {
    revokedSessions.clear();
}
