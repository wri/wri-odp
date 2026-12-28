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

function runJwt(token: Record<string, unknown>) {
    return authOptions.callbacks!.jwt!({ token } as any);
}

function authorize() {
    const provider = authOptions.providers[0] as any;
    return provider.options.authorize(
        { username: 'alice', password: 'secret' },
        { headers: {} }
    );
}

describe('sessions without a CKAN token', () => {
    beforeEach(() => {
        resetLoginRateLimitForTests();
    });

    afterEach(() => {
        vi.unstubAllGlobals();
        vi.restoreAllMocks();
    });

    it('rejects a session that has no CKAN token', async () => {
        const fetchMock = ckanReplies({ name: 'alice', sysadmin: false });
        await expect(runJwt({ sid: 'tokenless-1' })).rejects.toThrow(
            'Session has no CKAN token'
        );
        expect(fetchMock).not.toHaveBeenCalled();
    });

    it('keeps a session whose CKAN token is active', async () => {
        ckanReplies({ name: 'alice', sysadmin: true });
        await expect(
            runJwt({ sid: 'with-token-1', apikey: 'ckan-token' })
        ).resolves.toMatchObject({ apikey: 'ckan-token', sysadmin: true });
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
