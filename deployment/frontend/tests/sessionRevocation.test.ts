import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
    REDIS_CONNECT_TIMEOUT_MS,
    REVOCATION_GRACE_SECONDS,
    SESSION_MAX_AGE_SECONDS,
    clearLocalSessionRevocationForTests,
    hasRevocableSessionId,
    isSessionRevoked,
    redisConnectionUrl,
    resetSessionRevocationForTests,
    revokeSession,
    setSessionRevocationRedisForTests,
} from '../src/server/sessionRevocation';

const redisMock = vi.hoisted(() => ({
    createClient: vi.fn(),
}));

vi.mock('redis', () => ({
    createClient: redisMock.createClient,
}));

function createMemoryRedis() {
    const store = new Map<string, number>();
    return {
        async set(key: string, _value: string, options: { EX: number }) {
            store.set(key, Math.floor(Date.now() / 1000) + options.EX);
        },
        async ttl(key: string) {
            const expiresAt = store.get(key);
            if (!expiresAt) {
                return -2;
            }
            return Math.max(0, expiresAt - Math.floor(Date.now() / 1000));
        },
    };
}

describe('sessionRevocation', () => {
    const originalRedisUrl = process.env.REDIS_URL;

    beforeEach(() => {
        resetSessionRevocationForTests();
        redisMock.createClient.mockReset();
        delete process.env.REDIS_URL;
    });

    afterEach(() => {
        vi.useRealTimers();
        if (originalRedisUrl === undefined) {
            delete process.env.REDIS_URL;
        } else {
            process.env.REDIS_URL = originalRedisUrl;
        }
    });

    it('marks a session id as revoked until it expires', async () => {
        const sid = 'session-1';
        expect(await isSessionRevoked(sid)).toBe(false);
        await revokeSession(sid, Math.floor(Date.now() / 1000) + 60);
        expect(await isSessionRevoked(sid)).toBe(true);
    });

    it('ignores missing session ids', async () => {
        await revokeSession(undefined);
        expect(await isSessionRevoked(undefined)).toBe(false);
        expect(hasRevocableSessionId(undefined)).toBe(false);
        expect(hasRevocableSessionId('')).toBe(false);
        expect(hasRevocableSessionId('session-1')).toBe(true);
    });

    it('keeps a revocation after the local process map is cleared', async () => {
        setSessionRevocationRedisForTests(createMemoryRedis());
        const sid = 'session-shared';
        await revokeSession(sid, Math.floor(Date.now() / 1000) + 60);
        clearLocalSessionRevocationForTests();
        expect(await isSessionRevoked(sid)).toBe(true);
    });

    it.each([
        ['local memory', false],
        ['Redis', true],
    ])(
        'outlives a refreshed cookie when an older one signs out (%s)',
        async (_store, useRedis) => {
            vi.useFakeTimers();
            const signedOutAt = Date.now();
            setSessionRevocationRedisForTests(
                useRedis ? createMemoryRedis() : null
            );
            const sid = 'session-refreshed';
            await revokeSession(sid, Math.floor(signedOutAt / 1000) + 60);
            if (useRedis) {
                clearLocalSessionRevocationForTests();
            }

            vi.setSystemTime(signedOutAt + SESSION_MAX_AGE_SECONDS * 1000);
            expect(await isSessionRevoked(sid)).toBe(true);

            vi.setSystemTime(
                signedOutAt +
                    (SESSION_MAX_AGE_SECONDS + REVOCATION_GRACE_SECONDS + 1) *
                        1000
            );
            expect(await isSessionRevoked(sid)).toBe(false);
        }
    );

    it('adds the Redis password to a password-free URL', () => {
        expect(
            redisConnectionUrl('redis://wri-prod-redis-master:6379/2', 's3cret')
        ).toBe('redis://:s3cret@wri-prod-redis-master:6379/2');
    });

    it('encodes reserved characters in the Redis password', () => {
        expect(
            redisConnectionUrl(
                'redis://wri-prod-redis-master:6379/2',
                'p@ss:word'
            )
        ).toBe('redis://:p%40ss%3Aword@wri-prod-redis-master:6379/2');
    });

    it('percent-encodes Redis passwords that contain a percent sign', () => {
        expect(
            redisConnectionUrl(
                'redis://wri-prod-redis-master:6379/2',
                'p%ss'
            )
        ).toBe('redis://:p%25ss@wri-prod-redis-master:6379/2');
        expect(
            redisConnectionUrl(
                'redis://wri-prod-redis-master:6379/2',
                'p%40ss'
            )
        ).toBe('redis://:p%2540ss@wri-prod-redis-master:6379/2');
    });

    it('keeps a REDIS_URL that already includes a password', () => {
        expect(
            redisConnectionUrl(
                'redis://:already@wri-prod-redis-master:6379/2',
                'other'
            )
        ).toBe('redis://:already@wri-prod-redis-master:6379/2');
    });

    it('falls back when Redis connect never completes', async () => {
        process.env.REDIS_URL = 'redis://127.0.0.1:1/2';
        const destroy = vi.fn();
        redisMock.createClient.mockReturnValue({
            on: vi.fn(),
            connect: () => new Promise(() => undefined),
            destroy,
        });

        vi.useFakeTimers();
        const pending = isSessionRevoked('session-hang');
        await vi.advanceTimersByTimeAsync(REDIS_CONNECT_TIMEOUT_MS + 500);
        await expect(pending).resolves.toBe(false);
        expect(destroy).toHaveBeenCalled();
    });

    it('reconnects on a later check after a failed Redis connection', async () => {
        process.env.REDIS_URL = 'redis://127.0.0.1:6379/2';
        const store = new Map<string, number>();
        redisMock.createClient
            .mockReturnValueOnce({
                on: vi.fn(),
                connect: async () => {
                    throw new Error('connect refused');
                },
                destroy: vi.fn(),
            })
            .mockReturnValueOnce({
                on: vi.fn(),
                connect: async () => undefined,
                destroy: vi.fn(),
                async set(key: string, _value: string, options: { EX: number }) {
                    store.set(key, Math.floor(Date.now() / 1000) + options.EX);
                },
                async ttl(key: string) {
                    const expiresAt = store.get(key);
                    if (!expiresAt) {
                        return -2;
                    }
                    return Math.max(
                        0,
                        expiresAt - Math.floor(Date.now() / 1000)
                    );
                },
            });

        expect(await isSessionRevoked('session-retry')).toBe(false);
        await revokeSession(
            'session-retry',
            Math.floor(Date.now() / 1000) + 60
        );
        clearLocalSessionRevocationForTests();
        expect(await isSessionRevoked('session-retry')).toBe(true);
        expect(redisMock.createClient).toHaveBeenCalledTimes(2);
    });
});
