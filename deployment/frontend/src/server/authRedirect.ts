/**
 * Keep post-login redirects on the portal origin.
 *
 * A string prefix check treats attacker URLs such as
 * `${baseUrl}.evil.example` and `${baseUrl}@evil.example` as same-site.
 */
export function safeAuthRedirect(url: string, baseUrl: string): string {
    let base: URL;
    try {
        base = new URL(baseUrl);
    } catch {
        return baseUrl;
    }

    if (typeof url !== 'string' || url.length === 0 || url.includes('\\')) {
        return base.origin;
    }

    try {
        const target = new URL(url, base);
        if (target.origin !== base.origin) {
            return base.origin;
        }
        if (target.username || target.password) {
            return base.origin;
        }
        return target.toString();
    } catch {
        return base.origin;
    }
}
