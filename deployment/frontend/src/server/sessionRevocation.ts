const revokedSessions = new Map<string, number>();
const REDIS_KEY_PREFIX = 'wri:session:revoked:';

type RedisClient = {
    set: (
        key: string,
        value: string,
        options: { EX: number }
    ) => Promise<unknown>;
    ttl: (key: string) => Promise<number>;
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
        parsed.password = password;
        return parsed.toString();
    } catch {
        return url;
    }
}

async function getRedisClient(): Promise<RedisClient | null> {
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
                const { createClient } = await import('redis');
                const client = createClient({ url });
                client.on('error', (error) => {
                    console.error('Session revocation Redis error', error);
                });
                await client.connect();
                return client;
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
    const fallbackExpiry = nowSeconds() + 12 * 60 * 60;
    const expiry =
        typeof expiresAt === 'number' && expiresAt > nowSeconds()
            ? expiresAt
            : fallbackExpiry;
    rememberLocally(sid, expiry);

    const redis = await getRedisClient();
    if (!redis) {
        return;
    }
    try {
        await redis.set(redisKey(sid), '1', { EX: ttlSeconds(expiry) });
    } catch (error) {
        console.error('Failed to persist session revocation', error);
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

    const redis = await getRedisClient();
    if (!redis) {
        return false;
    }
    try {
        const remaining = await redis.ttl(redisKey(sid));
        if (remaining > 0) {
            rememberLocally(sid, nowSeconds() + remaining);
            return true;
        }
        return false;
    } catch (error) {
        console.error('Failed to read session revocation', error);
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
