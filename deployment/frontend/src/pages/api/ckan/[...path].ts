import { type NextApiRequest, type NextApiResponse } from 'next';
import { env } from '@/env.mjs';
import { getServerAuthSession } from '@/server/auth';
import {
    buildCkanProxyUrl,
    isAllowedCkanProxyAction,
    resolveCkanProxyPath,
} from '@/server/ckan/proxyPath';

export default async function handler(
    req: NextApiRequest,
    res: NextApiResponse
) {
    if (req.method !== 'GET' && req.method !== 'POST') {
        res.setHeader('Allow', 'GET, POST');
        return res.status(405).json({ error: 'Method not allowed' });
    }

    const path = resolveCkanProxyPath(req.query.path);
    const url = path ? buildCkanProxyUrl(path, env.CKAN_URL) : null;
    if (!path || !url) {
        return res.status(400).json({ error: 'Invalid CKAN path' });
    }
    if (!isAllowedCkanProxyAction(path)) {
        return res.status(403).json({ error: 'CKAN action not allowed' });
    }

    const session = await getServerAuthSession({ req, res });

    for (const [key, value] of Object.entries(req.query)) {
        if (key === 'path' || value === undefined) {
            continue;
        }
        if (Array.isArray(value)) {
            for (const item of value) {
                url.searchParams.append(key, item);
            }
        } else {
            url.searchParams.set(key, value);
        }
    }

    const headers: Record<string, string> = {
        'Content-Type':
            typeof req.headers['content-type'] === 'string'
                ? req.headers['content-type']
                : 'application/json',
    };
    if (session?.user.apikey) {
        headers.Authorization = session.user.apikey;
    }

    const response = await fetch(url, {
        method: req.method,
        headers,
        redirect: 'error',
        body:
            req.method === 'GET'
                ? undefined
                : typeof req.body === 'string'
                  ? req.body
                  : JSON.stringify(req.body ?? {}),
    });

    const data = await response.json();
    return res.status(response.status).json(data);
}
