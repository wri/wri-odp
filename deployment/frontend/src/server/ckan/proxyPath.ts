const ACTION_PATH = /^\/api\/(?:3\/)?action\/[a-z][a-z0-9_]*$/;
const SLASH = 47;

export const ALLOWED_CKAN_PROXY_ACTIONS = new Set([
    'datastore_info',
    'datastore_search_sql',
    'pending_dataset_show',
    'resource_show',
]);

export function ckanProxyAction(resolvedPath: string): string {
    return resolvedPath.slice(resolvedPath.lastIndexOf('/') + 1);
}

export function isAllowedCkanProxyAction(resolvedPath: string): boolean {
    return ALLOWED_CKAN_PROXY_ACTIONS.has(ckanProxyAction(resolvedPath));
}

function trimSlashes(value: string): string {
    let start = 0;
    let end = value.length;
    while (start < end && value.charCodeAt(start) === SLASH) {
        start += 1;
    }
    while (end > start && value.charCodeAt(end - 1) === SLASH) {
        end -= 1;
    }
    return value.slice(start, end);
}

function decodePathSegment(part: string): string | null {
    if (!part) {
        return null;
    }

    let decoded: string;
    try {
        decoded = decodeURIComponent(part);
    } catch {
        return null;
    }

    if (
        decoded === '.' ||
        decoded === '..' ||
        decoded.includes('/') ||
        decoded.includes('\\') ||
        /%2f|%5c/i.test(part) ||
        /[\u0000-\u001f\u007f]/.test(decoded)
    ) {
        return null;
    }

    return decoded;
}

export function resolveCkanProxyPath(
    pathParam: string | string[] | undefined
): string | null {
    const raw = Array.isArray(pathParam)
        ? pathParam.join('/')
        : (pathParam ?? '');
    const trimmed = trimSlashes(raw);
    if (!trimmed) {
        return null;
    }

    const safeParts: string[] = [];
    for (const part of trimmed.split('/')) {
        const decoded = decodePathSegment(part);
        if (!decoded) {
            return null;
        }
        safeParts.push(decoded);
    }

    const path = `/${safeParts.join('/')}`;
    if (!ACTION_PATH.test(path)) {
        return null;
    }

    return path;
}

export function buildCkanProxyUrl(
    resolvedPath: string,
    ckanUrl: string
): URL | null {
    if (!ACTION_PATH.test(resolvedPath)) {
        return null;
    }

    let base: URL;
    try {
        base = new URL(ckanUrl);
    } catch {
        return null;
    }

    if (base.protocol !== 'http:' && base.protocol !== 'https:') {
        return null;
    }

    const pathname = `${base.pathname.replace(/\/+$/, '')}${resolvedPath}`;
    const url = new URL(base.origin);
    url.pathname = pathname;
    if (
        url.origin !== base.origin ||
        url.pathname !== pathname ||
        url.username ||
        url.password
    ) {
        return null;
    }

    return url;
}
