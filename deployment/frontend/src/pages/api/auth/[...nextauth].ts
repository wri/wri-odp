import type { NextApiRequest, NextApiResponse } from 'next';
import NextAuth from 'next-auth';
import { authOptions } from '@/server/auth';
import {
    clientIp,
    LOGIN_LOCKOUT_MESSAGE,
    loginFailureDelayMs,
    loginRetryAfter,
    normalizeAccount,
    recordLoginFailure,
    recordLoginSuccess,
} from '@/server/loginRateLimit';
import { runWithClientIp } from '@/server/loginClientIp';

const nextAuth = NextAuth(authOptions);

function isCredentialsCallback(req: NextApiRequest): boolean {
    const path = req.url?.split('?')[0] ?? '';
    return req.method === 'POST' && path.endsWith('/callback/credentials');
}

function sleep(ms: number): Promise<void> {
    return new Promise((resolve) => {
        setTimeout(resolve, ms);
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
        res.setHeader('Retry-After', String(retryAfter));
        return res.status(429).json({
            error: LOGIN_LOCKOUT_MESSAGE,
            url: null,
        });
    }

    const delayMs = loginFailureDelayMs(ip, account);
    if (delayMs) {
        await sleep(delayMs);
    }

    await nextAuth(req, res);

    const location = String(res.getHeader('Location') ?? '');
    const failed =
        res.statusCode === 401 ||
        res.statusCode === 403 ||
        location.includes('/error') ||
        location.includes('CredentialsSignin');
    if (failed) {
        recordLoginFailure(ip, account);
        const lockedFor = loginRetryAfter(ip, account);
        if (lockedFor && !res.headersSent) {
            res.setHeader('Retry-After', String(lockedFor));
            return res.status(429).json({
                error: LOGIN_LOCKOUT_MESSAGE,
                url: null,
            });
        }
    } else if (res.statusCode > 0 && res.statusCode < 400) {
        recordLoginSuccess(account);
    }
}
