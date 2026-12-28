import { afterEach, describe, expect, it, vi } from 'vitest';
import {
    checkCkanSession,
    sysadminFromCkanSession,
} from '../src/server/ckanSession';

describe('sysadminFromCkanSession', () => {
    it('grants sysadmin only when CKAN currently reports it', () => {
        expect(
            sysadminFromCkanSession({
                state: 'active',
                name: 'admin',
                sysadmin: true,
            })
        ).toBe(true);
    });

    it('drops a stale sysadmin claim after CKAN demotes the account', () => {
        expect(
            sysadminFromCkanSession({
                state: 'active',
                name: 'admin',
                sysadmin: false,
            })
        ).toBe(false);
    });

    it('fails closed when CKAN cannot confirm the privilege', () => {
        expect(sysadminFromCkanSession({ state: 'unreachable' })).toBe(false);
        expect(sysadminFromCkanSession({ state: 'revoked' })).toBe(false);
    });
});

describe('checkCkanSession', () => {
    afterEach(() => {
        vi.unstubAllGlobals();
    });

    it('treats authentication failures as a revoked credential', async () => {
        vi.stubGlobal(
            'fetch',
            vi.fn().mockResolvedValue({
                ok: false,
                status: 403,
            })
        );

        await expect(
            checkCkanSession('token', 'http://ckan.example')
        ).resolves.toEqual({ state: 'revoked' });
    });

    it('treats transient CKAN errors as unreachable', async () => {
        vi.stubGlobal(
            'fetch',
            vi.fn().mockResolvedValue({
                ok: false,
                status: 503,
            })
        );

        await expect(
            checkCkanSession('token', 'http://ckan.example')
        ).resolves.toEqual({ state: 'unreachable' });
    });

    it('keeps an active session when CKAN validates the token', async () => {
        vi.stubGlobal(
            'fetch',
            vi.fn().mockResolvedValue({
                ok: true,
                status: 200,
                json: async () => ({
                    success: true,
                    result: { name: 'admin', sysadmin: true },
                }),
            })
        );

        await expect(
            checkCkanSession('token', 'http://ckan.example')
        ).resolves.toEqual({
            state: 'active',
            name: 'admin',
            sysadmin: true,
        });
    });
});
