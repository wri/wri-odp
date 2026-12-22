const ALLOWED_PREFIXES = ['/api/3/action/', '/api/action/'];

export function resolveCkanProxyPath(
    pathParam: string | string[] | undefined
): string | null {
    const joined = Array.isArray(pathParam)
        ? pathParam.join('/')
        : (pathParam ?? '');
    const path = `/${joined}`.replace(/\/{2,}/g, '/');

    if (
        !path ||
        path.includes('..') ||
        path.includes('\\') ||
        !ALLOWED_PREFIXES.some((prefix) => path.startsWith(prefix))
    ) {
        return null;
    }

    return path;
}
