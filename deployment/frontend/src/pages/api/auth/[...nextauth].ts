import type { NextApiRequest, NextApiResponse } from 'next';
import NextAuth from 'next-auth';
import { env } from '@/env.mjs';
import { authOptions } from '@/server/auth';
import {
    clientIp,
    LOGIN_LOCKOUT_MESSAGE,
    loginFailureDelayMs,
    loginRetryAfter,
    normalizeAccount,
    recordLoginFailure,
} from '@/server/loginRateLimit';
import { runWithClientIp } from '@/server/loginClientIp';
import { nextAuthErrorUrl } from '@/server/nextAuthErrorUrl';

const nextAuth = NextAuth(authOptions);

function isCredentialsCallback(req: NextApiRequest): boolean {
    // NextAuth dispatches on decoded catch-all segments, so an encoded path
    // such as /callback/%63redentials still reaches credentials authorize.
    const route = req.query.nextauth;
    return (
        req.method === 'POST' &&
        Array.isArray(route) &&
        route[0] === 'callback' &&
        route[1] === 'credentials'
    );
}

function sleep(ms: number): Promise<void> {
    return new Promise((resolve) => {
        setTimeout(resolve, ms);
    });
}

function lockoutResponse(
    res: NextApiResponse,
    retryAfter: number
) {
    res.setHeader('Retry-After', String(retryAfter));
    return res.status(429).json({
        error: LOGIN_LOCKOUT_MESSAGE,
        url: nextAuthErrorUrl(
            env.NEXTAUTH_URL ??
                process.env.NEXTAUTH_URL ??
                (process.env.VERCEL_URL
                    ? `https://${process.env.VERCEL_URL}`
                    : 'http://localhost:3000'),
            LOGIN_LOCKOUT_MESSAGE
        ),
    });
}

export default async function handler(
    req: NextApiRequest,
    res: NextApiResponse
) {
    return runWithClientIp(clientIp(req), () =>
        handleAuthRequest(req, res)
    );
}

async function handleAuthRequest(
    req: NextApiRequest,
    res: NextApiResponse
) {
    if (!isCredentialsCallback(req)) {
        return nextAuth(req, res);
    }

    const ip = clientIp(req);
    const account = normalizeAccount(req.body?.username);
    const retryAfter = loginRetryAfter(ip, account);
    if (retryAfter) {
        return lockoutResponse(res, retryAfter);
    }

    const delayMs = loginFailureDelayMs(ip, account);
    if (delayMs) {
        await sleep(delayMs);
    }

    await nextAuth(req, res);

    const location = String(res.getHeader('Location') ?? '');
    const failed =
        (res.statusCode === 401 ||
            res.statusCode === 403 ||
            location.includes('/error') ||
            location.includes('CredentialsSignin')) &&
        !location.includes('MFA_REQUIRED') &&
        !location.includes('MFA_SETUP_REQUIRED');
    if (failed) {
        recordLoginFailure(ip, account);
        const lockedFor = loginRetryAfter(ip, account);
        if (lockedFor && !res.headersSent) {
            return lockoutResponse(res, lockedFor);
        }
    }
    // Success is recorded in the credentials authorize callback. A missing or
    // invalid CSRF token also gets a 2xx/3xx response without signing in.
}
