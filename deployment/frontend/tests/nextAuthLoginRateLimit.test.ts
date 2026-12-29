import { createServer, type Server } from 'http';
import type { AddressInfo } from 'net';
import { afterAll, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';

const stub = vi.hoisted(() => ({ url: '' }));

vi.mock('@/env.mjs', () => ({
    env: {
        get CKAN_URL() {
            return stub.url;
        },
        NEXTAUTH_SECRET: 'test-secret',
        NEXTAUTH_URL: 'http://localhost:3000',
    },
}));

import handler from '@/pages/api/auth/[...nextauth]';
import {
    loginRetryAfter,
    recordLoginFailure,
    resetLoginRateLimitForTests,
} from '@/server/loginRateLimit';

let server: Server;

beforeAll(async () => {
    process.env.NEXTAUTH_SECRET = 'test-secret';
    process.env.NEXTAUTH_URL = 'http://localhost:3000';
    server = createServer((req, res) => {
        let body = '';
        req.on('data', (chunk) => (body += chunk));
        req.on('end', () => {
            res.setHeader('Content-Type', 'application/json');
            if (req.url?.includes('user_session_validate')) {
                res.end(
                    JSON.stringify({
                        success: true,
                        result: { name: 'alice', sysadmin: false },
                    })
                );
                return;
            }
            const { id, password } = JSON.parse(body || '{}');
            if (id === 'alice' && password === 'correct') {
                res.end(
                    JSON.stringify({
                        success: true,
                        result: {
                            id: 'user-1',
                            name: 'alice',
                            frontend_token: 'jwt',
                        },
                    })
                );
            } else {
                res.end(
                    JSON.stringify({
                        success: true,
                        result: { errors: { auth: ['incorrect'] } },
                    })
                );
            }
        });
    });
    await new Promise<void>((resolve) => server.listen(0, resolve));
    stub.url = `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
});

afterAll(() => {
    server.close();
});

type HandlerResponse = {
    statusCode: number;
    headers: Record<string, unknown>;
    body: unknown;
    getHeader(name: string): unknown;
    setHeader(name: string, value: unknown): void;
    status(code: number): HandlerResponse;
    json(body: unknown): HandlerResponse;
    send(body: unknown): HandlerResponse;
    end(body?: unknown): HandlerResponse;
    redirect: (...args: unknown[]) => HandlerResponse;
};

function credentialsRequest(fields: Record<string, string>) {
    return {
        method: 'POST',
        url: '/api/auth/callback/credentials',
        query: { nextauth: ['callback', 'credentials'] },
        body: { callbackUrl: 'http://localhost:3000', json: 'true', ...fields },
        cookies: {},
        headers: { host: 'localhost:3000', 'content-type': 'application/x-www-form-urlencoded' },
        socket: { remoteAddress: '203.0.113.31' },
    };
}

function handlerResponse(): HandlerResponse {
    const res: HandlerResponse = {
        statusCode: 200,
        headers: {},
        body: undefined,
        getHeader: (name) => res.headers[name.toLowerCase()],
        setHeader: (name, value) => {
            res.headers[name.toLowerCase()] = value;
        },
        status(code) {
            res.statusCode = code;
            return res;
        },
        json(body) {
            res.body = body;
            return res;
        },
        send(body) {
            res.body = body;
            return res;
        },
        end(body) {
            res.body = body ?? res.body;
            return res;
        },
        redirect: () => res,
    };
    return res;
}

async function csrfToken(): Promise<{
    token: string;
    cookies: Record<string, string>;
}> {
    const res = handlerResponse();
    await handler(
        {
            method: 'GET',
            url: '/api/auth/csrf',
            query: { nextauth: ['csrf'] },
            cookies: {},
            headers: { host: 'localhost:3000' },
        } as any,
        res as any
    );
    const setCookies = ([] as string[]).concat(
        (res.getHeader('set-cookie') as string[] | string) ?? []
    );
    const cookie = setCookies.find((value) => value.includes('csrf-token=')) ?? '';
    const pair = cookie.split(';')[0] ?? '';
    const separator = pair.indexOf('=');
    const name = pair.slice(0, separator);
    const value = decodeURIComponent(pair.slice(separator + 1));
    const token =
        (res.body as { csrfToken?: string } | undefined)?.csrfToken ??
        value.split('|')[0] ??
        '';
    return { token, cookies: name ? { [name]: value } : {} };
}

describe('credentials callback rate limiting', () => {
    beforeEach(() => {
        resetLoginRateLimitForTests();
    });

    it('keeps failures after a callback without a CSRF token', async () => {
        const ip = '203.0.113.31';
        for (let i = 0; i < 4; i += 1) {
            recordLoginFailure(ip, 'alice');
        }

        const res = handlerResponse();
        await handler(
            credentialsRequest({ username: 'alice', password: 'wrong' }) as any,
            res as any
        );
        expect(JSON.stringify(res.body)).toContain('csrf=true');

        recordLoginFailure(ip, 'alice');
        expect(loginRetryAfter(ip, 'alice')).toBeGreaterThan(0);
    });

    it('counts a wrong password and clears failures after a verified login', async () => {
        const ip = '203.0.113.31';
        const { token, cookies } = await csrfToken();
        expect(token).not.toBe('');

        for (let i = 0; i < 4; i += 1) {
            const failed = credentialsRequest({
                username: 'alice',
                password: 'wrong',
                csrfToken: token,
            });
            failed.cookies = cookies;
            const failedRes = handlerResponse();
            await handler(failed as any, failedRes as any);
            expect(failedRes.statusCode).toBe(401);
        }
        recordLoginFailure(ip, 'alice');
        expect(loginRetryAfter(ip, 'alice')).toBeGreaterThan(0);

        resetLoginRateLimitForTests();
        for (let i = 0; i < 4; i += 1) {
            recordLoginFailure(ip, 'alice');
        }
        const ok = credentialsRequest({
            username: 'alice',
            password: 'correct',
            csrfToken: token,
        });
        ok.cookies = cookies;
        const okRes = handlerResponse();
        await handler(ok as any, okRes as any);
        expect(JSON.stringify(okRes.body)).not.toContain('csrf=true');
        recordLoginFailure(ip, 'alice');
        expect(loginRetryAfter(ip, 'alice')).toBe(0);
    });

    it('applies lockout to an encoded credentials callback path', async () => {
        const ip = '203.0.113.31';
        for (let i = 0; i < 5; i += 1) {
            recordLoginFailure(ip, 'alice');
        }
        expect(loginRetryAfter(ip, 'alice')).toBeGreaterThan(0);

        const encoded = credentialsRequest({
            username: 'alice',
            password: 'wrong',
        });
        encoded.url = '/api/auth/callback/%63redentials';
        const res = handlerResponse();
        await handler(encoded as any, res as any);
        expect(res.statusCode).toBe(429);
        expect(JSON.stringify(res.body)).toContain(
            'Too many login attempts'
        );
    });
});
