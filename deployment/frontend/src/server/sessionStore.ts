import {
    REDIS_COMMAND_TIMEOUT_MS,
    SESSION_MAX_AGE_SECONDS,
    getSessionRedisClient,
    hasRevocableSessionId,
    withRedisTimeout,
} from '@/server/sessionRevocation';

const REDIS_KEY_PREFIX = 'wri:session:active:';
/** Idle timeout. NextAuth JWT sessions otherwise stay alive while the cookie is reused. */
export const SESSION_IDLE_TIMEOUT_SECONDS = 30 * 60;
/** NextAuth database sessions refresh after this interval. JWT idle checks use the store. */
export const SESSION_UPDATE_AGE_SECONDS = 5 * 60;

export type StoredSession = {
    createdAt: number;
    lastActive: number;
};

const localSessions = new Map<string, StoredSession>();

function nowSeconds(): number {
    return Math.floor(Date.now() / 1000);
}

function redisKey(sid: string): string {
    return `${REDIS_KEY_PREFIX}${sid}`;
}

function ttlSeconds(createdAt: number): number {
    return Math.max(1, createdAt + SESSION_MAX_AGE_SECONDS - nowSeconds());
}

function pruneExpired(): void {
    const now = nowSeconds();
    for (const [sid, session] of localSessions) {
        if (session.createdAt + SESSION_MAX_AGE_SECONDS <= now) {
            localSessions.delete(sid);
        }
    }
}

function parseStoredSession(value: string | null): StoredSession | null {
    if (!value) {
        return null;
    }
    try {
        const parsed = JSON.parse(value) as Partial<StoredSession>;
        if (
            typeof parsed.createdAt === 'number' &&
            Number.isFinite(parsed.createdAt) &&
            typeof parsed.lastActive === 'number' &&
            Number.isFinite(parsed.lastActive)
        ) {
            return {
                createdAt: parsed.createdAt,
                lastActive: parsed.lastActive,
            };
        }
    } catch {
        return null;
    }
    return null;
}

async function writeSession(sid: string, session: StoredSession): Promise<void> {
    pruneExpired();
    localSessions.set(sid, session);

    const redis = await getSessionRedisClient();
    if (!redis) {
        return;
    }
    try {
        await withRedisTimeout(
            redis.set(redisKey(sid), JSON.stringify(session), {
                EX: ttlSeconds(session.createdAt),
            }),
            REDIS_COMMAND_TIMEOUT_MS
        );
    } catch (error) {
        console.error('Failed to persist session activity', error);
    }
}

export function isSessionIdle(session: StoredSession, now: number = nowSeconds()): boolean {
    return now - session.lastActive > SESSION_IDLE_TIMEOUT_SECONDS;
}

export function isSessionExpired(session: StoredSession, now: number = nowSeconds()): boolean {
    return now - session.createdAt > SESSION_MAX_AGE_SECONDS;
}

export async function readSession(sid: string | undefined): Promise<StoredSession | null> {
    if (!hasRevocableSessionId(sid)) {
        return null;
    }
    pruneExpired();
    const local = localSessions.get(sid);
    if (local) {
        return local;
    }

    const redis = await getSessionRedisClient();
    if (!redis?.get) {
        return null;
    }
    try {
        const stored = parseStoredSession(
            await withRedisTimeout(redis.get(redisKey(sid)), REDIS_COMMAND_TIMEOUT_MS)
        );
        if (stored) {
            localSessions.set(sid, stored);
        }
        return stored;
    } catch (error) {
        console.error('Failed to read session activity', error);
        return null;
    }
}

export async function startSession(sid: string): Promise<StoredSession> {
    const now = nowSeconds();
    const session = { createdAt: now, lastActive: now };
    await writeSession(sid, session);
    return session;
}

export async function touchSession(sid: string, fallback: StoredSession): Promise<StoredSession> {
    const existing = (await readSession(sid)) ?? fallback;
    const session = {
        createdAt: existing.createdAt,
        lastActive: nowSeconds(),
    };
    await writeSession(sid, session);
    return session;
}

export async function endSession(sid: string | undefined): Promise<void> {
    if (!hasRevocableSessionId(sid)) {
        return;
    }
    localSessions.delete(sid);

    const redis = await getSessionRedisClient();
    if (!redis?.del) {
        return;
    }
    try {
        await withRedisTimeout(redis.del(redisKey(sid)), REDIS_COMMAND_TIMEOUT_MS);
    } catch (error) {
        console.error('Failed to delete session activity', error);
    }
}

export function resetSessionStoreForTests(): void {
    localSessions.clear();
}

export function clearLocalSessionStoreForTests(): void {
    localSessions.clear();
}
