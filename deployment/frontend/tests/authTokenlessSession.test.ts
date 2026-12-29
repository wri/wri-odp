import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/env.mjs', () => ({
    env: { CKAN_URL: 'http://ckan.test', NEXTAUTH_SECRET: 'test-secret' },
}));

import { authOptions } from '@/server/auth';
import {
    loginRetryAfter,
    recordLoginFailure,
    resetLoginRateLimitForTests,
} from '@/server/loginRateLimit';
import {
    SESSION_MAX_AGE_SECONDS,
    resetSessionRevocationForTests,
} from '@/server/sessionRevocation';
import { SESSION_IDLE_TIMEOUT_SECONDS, resetSessionStoreForTests } from '@/server/sessionStore';

function ckanReplies(result: unknown) {
    const fetchMock = vi.fn(() =>
        Promise.resolve(
            new Response(JSON.stringify({ success: true, result }), {
                status: 200,
            })
        )
    );
    vi.stubGlobal('fetch', fetchMock);
    return fetchMock;
}

function runJwt(token: Record<string, unknown>, user?: Record<string, unknown>) {
    return authOptions.callbacks!.jwt!({ token, user } as any);
}

function authorize() {
    const provider = authOptions.providers[0] as any;
    return provider.options.authorize({ username: 'alice', password: 'secret' }, { headers: {} });
}

describe('sessions without a CKAN token', () => {
    beforeEach(() => {
        resetLoginRateLimitForTests();
        resetSessionRevocationForTests();
        resetSessionStoreForTests();
    });

    afterEach(() => {
        vi.useRealTimers();
        vi.unstubAllGlobals();
        vi.restoreAllMocks();
    });

    it('rejects a session that has no CKAN token', async () => {
        const fetchMock = ckanReplies({ name: 'alice', sysadmin: false });
        await expect(runJwt({ sid: 'tokenless-1' })).rejects.toThrow('Session has no CKAN token');
        expect(fetchMock).not.toHaveBeenCalled();
    });

    it('keeps a session whose CKAN token is active', async () => {
        ckanReplies({ name: 'alice', sysadmin: true });
        await expect(
            runJwt({
                sid: 'with-token-1',
                apikey: 'ckan-token',
                iat: Math.floor(Date.now() / 1000),
            })
        ).resolves.toMatchObject({ apikey: 'ckan-token', sysadmin: true });
    });

    it('keeps a session when CKAN is briefly unreachable', async () => {
        vi.spyOn(console, 'error').mockImplementation(() => undefined);
        vi.stubGlobal(
            'fetch',
            vi.fn(() => Promise.reject(new Error('CKAN down')))
        );
        await expect(
            runJwt({
                sid: 'outage-1',
                apikey: 'ckan-token',
                sysadmin: true,
                iat: Math.floor(Date.now() / 1000),
            })
        ).resolves.toMatchObject({
            apikey: 'ckan-token',
            sysadmin: false,
        });
    });

    it('remembers a confirmed CKAN revocation across a later outage', async () => {
        vi.spyOn(console, 'error').mockImplementation(() => undefined);
        vi.stubGlobal(
            'fetch',
            vi.fn(() =>
                Promise.resolve(
                    new Response(JSON.stringify({ success: false }), {
                        status: 401,
                    })
                )
            )
        );
        await expect(
            runJwt({
                sid: 'revoked-1',
                apikey: 'ckan-token',
                iat: Math.floor(Date.now() / 1000),
            })
        ).rejects.toThrow('Session revoked');

        vi.stubGlobal(
            'fetch',
            vi.fn(() => Promise.reject(new Error('CKAN down')))
        );
        await expect(
            runJwt({
                sid: 'revoked-1',
                apikey: 'ckan-token',
                iat: Math.floor(Date.now() / 1000),
            })
        ).rejects.toThrow('Session revoked');
    });

    it('rejects a password login that returns no CKAN token', async () => {
        vi.spyOn(console, 'error').mockImplementation(() => undefined);
        ckanReplies({ id: 'user-1', name: 'alice' });
        await expect(authorize()).rejects.toBeTruthy();
    });

    it('accepts a password login that returns a CKAN token', async () => {
        ckanReplies({ id: 'user-1', name: 'alice', frontend_token: 'jwt' });
        await expect(authorize()).resolves.toMatchObject({ apikey: 'jwt' });
    });

    it('uses a 30-minute idle timeout instead of the NextAuth 30-day default', () => {
        expect(authOptions.session?.maxAge).toBe(SESSION_IDLE_TIMEOUT_SECONDS);
        expect(authOptions.session?.updateAge).toBe(5 * 60);
        expect(authOptions.jwt?.maxAge).toBe(SESSION_IDLE_TIMEOUT_SECONDS);
        expect(SESSION_IDLE_TIMEOUT_SECONDS).toBe(30 * 60);
        expect(SESSION_MAX_AGE_SECONDS).toBe(12 * 60 * 60);
    });

    it('starts a server-side session record on login', async () => {
        ckanReplies({ name: 'alice', sysadmin: false });
        const token = await runJwt({ sid: 'login-1' }, { apikey: 'ckan-token', sysadmin: false });
        expect(token).toMatchObject({
            apikey: 'ckan-token',
            sid: 'login-1',
        });
        expect(typeof token.authTime).toBe('number');
        expect(typeof token.lastActive).toBe('number');
    });

    it('rejects a session that has been idle past the timeout', async () => {
        vi.useFakeTimers();
        vi.setSystemTime(new Date('2026-01-01T00:00:00Z'));
        ckanReplies({ name: 'alice', sysadmin: false });
        await runJwt({ sid: 'idle-1' }, { apikey: 'ckan-token', sysadmin: false });

        vi.setSystemTime(Date.now() + (SESSION_IDLE_TIMEOUT_SECONDS + 1) * 1000);
        ckanReplies({ name: 'alice', sysadmin: false });
        await expect(
            runJwt({
                sid: 'idle-1',
                apikey: 'ckan-token',
                authTime: Math.floor(Date.now() / 1000) - SESSION_IDLE_TIMEOUT_SECONDS - 1,
            })
        ).rejects.toThrow('Session revoked');
    });

    it('keeps an active session inside the idle window', async () => {
        vi.useFakeTimers();
        vi.setSystemTime(new Date('2026-01-01T00:00:00Z'));
        ckanReplies({ name: 'alice', sysadmin: false });
        await runJwt({ sid: 'active-1' }, { apikey: 'ckan-token', sysadmin: false });

        vi.setSystemTime(Date.now() + (SESSION_IDLE_TIMEOUT_SECONDS - 30) * 1000);
        ckanReplies({ name: 'alice', sysadmin: false });
        await expect(runJwt({ sid: 'active-1', apikey: 'ckan-token' })).resolves.toMatchObject({
            apikey: 'ckan-token',
        });
    });

    it('rejects a session after the absolute 12-hour lifetime', async () => {
        vi.useFakeTimers();
        const startedAt = new Date('2026-01-01T00:00:00Z').getTime();
        vi.setSystemTime(startedAt);
        ckanReplies({ name: 'alice', sysadmin: true });
        await runJwt({ sid: 'absolute-1' }, { apikey: 'ckan-token', sysadmin: true });

        for (
            let elapsed = SESSION_IDLE_TIMEOUT_SECONDS - 60;
            elapsed < SESSION_MAX_AGE_SECONDS;
            elapsed += SESSION_IDLE_TIMEOUT_SECONDS - 60
        ) {
            vi.setSystemTime(startedAt + elapsed * 1000);
            ckanReplies({ name: 'alice', sysadmin: true });
            await runJwt({ sid: 'absolute-1', apikey: 'ckan-token' });
        }

        vi.setSystemTime(startedAt + (SESSION_MAX_AGE_SECONDS + 1) * 1000);
        ckanReplies({ name: 'alice', sysadmin: true });
        await expect(
            runJwt({
                sid: 'absolute-1',
                apikey: 'ckan-token',
                authTime: Math.floor(startedAt / 1000),
            })
        ).rejects.toThrow('Session revoked');
    });

    it('clears login failures only after credentials are verified', async () => {
        const ip = '203.0.113.30';
        for (let i = 0; i < 4; i += 1) {
            recordLoginFailure(ip, 'alice');
        }

        vi.spyOn(console, 'error').mockImplementation(() => undefined);
        ckanReplies({ errors: { auth: ['incorrect'] } });
        await expect(authorize()).rejects.toBeTruthy();
        recordLoginFailure(ip, 'alice');
        expect(loginRetryAfter(ip, 'alice')).toBeGreaterThan(0);

        resetLoginRateLimitForTests();
        for (let i = 0; i < 4; i += 1) {
            recordLoginFailure(ip, 'alice');
        }
        ckanReplies({ id: 'user-1', name: 'alice', frontend_token: 'jwt' });
        await authorize();
        recordLoginFailure(ip, 'alice');
        expect(loginRetryAfter(ip, 'alice')).toBe(0);
    });
});
