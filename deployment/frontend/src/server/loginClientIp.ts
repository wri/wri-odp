import { AsyncLocalStorage } from 'async_hooks';

const clientIpStore = new AsyncLocalStorage<{ ip: string }>();

export function runWithClientIp<T>(ip: string, fn: () => T): T {
    return clientIpStore.run({ ip }, fn);
}

export function currentClientIp(): string | undefined {
    return clientIpStore.getStore()?.ip;
}

export function ckanLoginHeaders(
    ip?: string | null
): Record<string, string> {
    const headers: Record<string, string> = {
        'Content-Type': 'application/json',
    };
    if (ip && ip !== 'unknown') {
        headers['X-Forwarded-For'] = ip;
    }
    return headers;
}
