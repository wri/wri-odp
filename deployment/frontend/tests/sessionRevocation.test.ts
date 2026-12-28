import { beforeEach, describe, expect, it } from 'vitest';
import {
    clearLocalSessionRevocationForTests,
    hasRevocableSessionId,
    isSessionRevoked,
    redisConnectionUrl,
    resetSessionRevocationForTests,
    revokeSession,
    setSessionRevocationRedisForTests,
} from '../src/server/sessionRevocation';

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
    beforeEach(() => {
        resetSessionRevocationForTests();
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

    it('keeps a REDIS_URL that already includes a password', () => {
        expect(
            redisConnectionUrl(
                'redis://:already@wri-prod-redis-master:6379/2',
                'other'
            )
        ).toBe('redis://:already@wri-prod-redis-master:6379/2');
    });
});
