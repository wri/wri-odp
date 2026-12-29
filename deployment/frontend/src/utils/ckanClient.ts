/** Same-origin CKAN Action API URL. The Next.js proxy attaches the session token. */
export function ckanProxyUrl(path: string): string {
    return `/api/ckan${path.startsWith('/') ? path : `/${path}`}`;
}
