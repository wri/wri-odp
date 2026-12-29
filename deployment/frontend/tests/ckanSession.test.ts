import { afterEach, describe, expect, it, vi } from 'vitest';
import {
    CKAN_LOGOUT_TIMEOUT_MS,
    CKAN_SESSION_TIMEOUT_MS,
    checkCkanSession,
    revokeCkanSessionToken,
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
        vi.restoreAllMocks();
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

    it('treats a stalled CKAN session check as unreachable', async () => {
        const controller = new AbortController();
        const timeoutSpy = vi
            .spyOn(AbortSignal, 'timeout')
            .mockReturnValue(controller.signal);
        vi.stubGlobal(
            'fetch',
            vi.fn((_url: string, init?: RequestInit) => {
                return new Promise((_resolve, reject) => {
                    const signal = init?.signal;
                    if (!signal) {
                        reject(new Error('missing abort signal'));
                        return;
                    }
                    signal.addEventListener('abort', () => {
                        reject(
                            signal.reason instanceof Error
                                ? signal.reason
                                : new Error('aborted')
                        );
                    });
                });
            })
        );

        const pending = checkCkanSession('token', 'http://ckan.example');
        controller.abort();
        await expect(pending).resolves.toEqual({ state: 'unreachable' });
        expect(timeoutSpy).toHaveBeenCalledWith(CKAN_SESSION_TIMEOUT_MS);
    });

    it('treats a stalled CKAN session body as unreachable', async () => {
        const controller = new AbortController();
        vi.spyOn(AbortSignal, 'timeout').mockReturnValue(controller.signal);
        vi.stubGlobal(
            'fetch',
            vi.fn().mockResolvedValue({
                ok: true,
                status: 200,
                json: () =>
                    new Promise((_resolve, reject) => {
                        if (controller.signal.aborted) {
                            reject(new Error('aborted'));
                            return;
                        }
                        controller.signal.addEventListener('abort', () => {
                            reject(new Error('aborted'));
                        });
                    }),
            })
        );

        const pending = checkCkanSession('token', 'http://ckan.example');
        await Promise.resolve();
        controller.abort();
        await expect(pending).resolves.toEqual({ state: 'unreachable' });
    });
});

describe('revokeCkanSessionToken', () => {
    afterEach(() => {
        vi.restoreAllMocks();
        vi.unstubAllGlobals();
    });

    it('revokes only the signing-out credential', async () => {
        const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200 });
        vi.stubGlobal('fetch', fetchMock);

        await revokeCkanSessionToken('session-token', 'http://ckan.example');

        expect(fetchMock).toHaveBeenCalledWith(
            'http://ckan.example/api/3/action/user_logout',
            expect.objectContaining({
                method: 'POST',
                headers: {
                    Authorization: 'session-token',
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({}),
                signal: expect.any(AbortSignal),
            })
        );
    });

    it('aborts a stalled CKAN logout request', async () => {
        const controller = new AbortController();
        const timeoutSpy = vi
            .spyOn(AbortSignal, 'timeout')
            .mockReturnValue(controller.signal);
        vi.stubGlobal(
            'fetch',
            vi.fn((_url: string, init?: RequestInit) => {
                return new Promise((_resolve, reject) => {
                    const signal = init?.signal;
                    if (!signal) {
                        reject(new Error('missing abort signal'));
                        return;
                    }
                    signal.addEventListener('abort', () => {
                        reject(
                            signal.reason instanceof Error
                                ? signal.reason
                                : new Error('aborted')
                        );
                    });
                });
            })
        );

        const pending = revokeCkanSessionToken(
            'session-token',
            'http://ckan.example'
        );
        controller.abort();
        await expect(pending).rejects.toThrow();
        expect(timeoutSpy).toHaveBeenCalledWith(CKAN_LOGOUT_TIMEOUT_MS);
    });
});
