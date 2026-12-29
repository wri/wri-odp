export function nextAuthErrorUrl(baseUrl: string, error: string): string {
    const origin = /^https?:\/\//i.test(baseUrl)
        ? baseUrl
        : `https://${baseUrl}`;
    return new URL(`/?error=${encodeURIComponent(error)}`, origin).toString();
}
