import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
    SESSION_MAX_AGE_SECONDS,
    resetSessionRevocationForTests,
    setSessionRevocationRedisForTests,
} from '../src/server/sessionRevocation';
import {
    SESSION_IDLE_TIMEOUT_SECONDS,
    clearLocalSessionStoreForTests,
    endSession,
    isSessionExpired,
    isSessionIdle,
    readSession,
    resetSessionStoreForTests,
    startSession,
    touchSession,
} from '../src/server/sessionStore';

function createMemoryRedis() {
    const store = new Map<string, { value: string; expiresAt: number }>();
    return {
        async set(key: string, value: string, options: { EX: number }) {
            store.set(key, {
                value,
                expiresAt: Math.floor(Date.now() / 1000) + options.EX,
            });
        },
        async get(key: string) {
            const entry = store.get(key);
            if (!entry) {
                return null;
            }
            if (entry.expiresAt <= Math.floor(Date.now() / 1000)) {
                store.delete(key);
                return null;
            }
            return entry.value;
        },
        async del(key: string) {
            store.delete(key);
        },
        async ttl(key: string) {
            const entry = store.get(key);
            if (!entry) {
                return -2;
            }
            return Math.max(0, entry.expiresAt - Math.floor(Date.now() / 1000));
        },
    };
}

describe('sessionStore', () => {
    beforeEach(() => {
        resetSessionRevocationForTests();
        resetSessionStoreForTests();
    });

    afterEach(() => {
        vi.useRealTimers();
    });

    it('records a new session and reports it as active', async () => {
        const session = await startSession('sid-1');
        expect(await readSession('sid-1')).toEqual(session);
        expect(isSessionIdle(session)).toBe(false);
        expect(isSessionExpired(session)).toBe(false);
    });

    it('treats a session as idle after the timeout', async () => {
        vi.useFakeTimers();
        const session = await startSession('sid-idle');
        vi.setSystemTime(Date.now() + (SESSION_IDLE_TIMEOUT_SECONDS + 1) * 1000);
        expect(isSessionIdle(session)).toBe(true);
    });

    it('treats a session as expired after the absolute lifetime', async () => {
        vi.useFakeTimers();
        const session = await startSession('sid-expired');
        vi.setSystemTime(Date.now() + (SESSION_MAX_AGE_SECONDS + 1) * 1000);
        expect(isSessionExpired(session)).toBe(true);
    });

    it('keeps activity in Redis after the local map is cleared', async () => {
        setSessionRevocationRedisForTests(createMemoryRedis());
        const session = await startSession('sid-shared');
        clearLocalSessionStoreForTests();
        expect(await readSession('sid-shared')).toEqual(session);
    });

    it('updates lastActive without changing createdAt', async () => {
        vi.useFakeTimers();
        const started = await startSession('sid-touch');
        vi.setSystemTime(Date.now() + 60 * 1000);
        const touched = await touchSession('sid-touch', started);
        expect(touched.createdAt).toBe(started.createdAt);
        expect(touched.lastActive).toBeGreaterThan(started.lastActive);
    });

    it('drops a session on logout', async () => {
        await startSession('sid-logout');
        await endSession('sid-logout');
        expect(await readSession('sid-logout')).toBeNull();
    });
});
