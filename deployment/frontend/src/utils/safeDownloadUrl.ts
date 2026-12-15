/**
 * Absolute http(s) URL safe to pass to window.open.
 * Relative paths resolve against base so the data-api download proxy still works.
 * javascript:, data:, and other schemes return null.
 */
export function safeDownloadUrl(
    url: string | null | undefined,
    base: string
): string | null {
    if (!url || !url.trim()) {
        return null;
    }

    let parsed: URL;
    try {
        parsed = new URL(url, base);
    } catch {
        return null;
    }

    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
        return null;
    }

    return parsed.href;
}

export function openSafeDownloadUrl(url: string | null | undefined): void {
    if (typeof window === 'undefined') {
        return;
    }

    const safe = safeDownloadUrl(url, window.location.origin);
    if (!safe) {
        return;
    }

    window.open(safe, '_blank', 'noopener,noreferrer');
}
