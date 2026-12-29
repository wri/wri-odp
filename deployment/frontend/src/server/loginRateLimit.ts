import { isIP } from 'net';
import { createBoundedRateLimitStore } from '@/server/boundedRateLimitStore';

type AttemptState = {
    failures: number;
    windowStart: number;
    lockedUntil: number;
};

const MAX_ACCOUNT_FAILURES = 5;
const MAX_IP_FAILURES = 25;
const WINDOW_MS = 15 * 60 * 1000;
const LOCKOUT_MS = 15 * 60 * 1000;
const DELAY_AFTER = 3;
const DELAY_STEP_MS = 400;
const DELAY_CAP_MS = 2000;

const accountAttempts = createBoundedRateLimitStore<AttemptState>(WINDOW_MS);
const ipAttempts = createBoundedRateLimitStore<AttemptState>(WINDOW_MS);

export const LOGIN_LOCKOUT_MESSAGE =
    'Too many login attempts. Try again later.';

function now(): number {
    return Date.now();
}

function freshState(): AttemptState {
    return { failures: 0, windowStart: now(), lockedUntil: 0 };
}

function isLocked(state: AttemptState | undefined, ts: number): boolean {
    return Boolean(state && state.lockedUntil > ts);
}

export function normalizeAccount(value: unknown): string {
    return typeof value === 'string' ? value.trim().toLowerCase() : '';
}

function parseIp(value: string | undefined): string | null {
    if (!value) {
        return null;
    }
    let candidate = value.trim();
    if (candidate.startsWith('[') && candidate.endsWith(']')) {
        candidate = candidate.slice(1, -1);
    }
    candidate = candidate.split('%')[0] ?? candidate;
    if (candidate.toLowerCase().startsWith('::ffff:')) {
        const mapped = candidate.slice(7);
        if (isIP(mapped) === 4) {
            return mapped;
        }
    }
    return isIP(candidate) ? candidate : null;
}

function ipv4ToInt(ip: string): number {
    return ip.split('.').reduce((acc, octet) => (acc << 8) + Number(octet), 0) >>> 0;
}

function isTrustedProxy(ip: string): boolean {
    if (isIP(ip) === 4) {
        const value = ipv4ToInt(ip);
        const inRange = (start: string, bits: number) => {
            const mask = bits === 0 ? 0 : (~0 << (32 - bits)) >>> 0;
            return (value & mask) === (ipv4ToInt(start) & mask);
        };
        return (
            inRange('10.0.0.0', 8) ||
            inRange('172.16.0.0', 12) ||
            inRange('192.168.0.0', 16) ||
            inRange('127.0.0.0', 8) ||
            inRange('169.254.0.0', 16)
        );
    }
    const normalized = ip.toLowerCase();
    return (
        normalized === '::1' ||
        normalized.startsWith('fc') ||
        normalized.startsWith('fd') ||
        normalized.startsWith('fe8') ||
        normalized.startsWith('fe9') ||
        normalized.startsWith('fea') ||
        normalized.startsWith('feb')
    );
}

export function clientIp(req: {
    headers: Record<string, string | string[] | undefined>;
    socket?: { remoteAddress?: string };
}): string {
    const remote = parseIp(req.socket?.remoteAddress) ?? 'unknown';
    if (remote === 'unknown' || !isTrustedProxy(remote)) {
        return remote;
    }
    const forwarded = req.headers['x-forwarded-for'];
    const raw = Array.isArray(forwarded) ? forwarded[0] : forwarded;
    const candidate = parseIp(raw?.split(',')[0]);
    return candidate ?? remote;
}

export function loginRetryAfter(ip: string, account: string): number {
    const ts = now();
    const ipState = ipAttempts.peek(ip);
    if (ipState && isLocked(ipState, ts)) {
        return Math.ceil((ipState.lockedUntil - ts) / 1000);
    }
    const accountState = account ? accountAttempts.peek(account) : undefined;
    const lockedUntil = Math.max(
        ipState?.lockedUntil ?? 0,
        accountState?.lockedUntil ?? 0
    );
    if (lockedUntil > ts) {
        return Math.ceil((lockedUntil - ts) / 1000);
    }
    return 0;
}

export function loginFailureDelayMs(ip: string, account: string): number {
    const ipFailures = ipAttempts.peek(ip)?.failures ?? 0;
    const accountFailures = account
        ? (accountAttempts.peek(account)?.failures ?? 0)
        : 0;
    const failures = Math.max(ipFailures, accountFailures);
    if (failures < DELAY_AFTER) {
        return 0;
    }
    return Math.min((failures - DELAY_AFTER + 1) * DELAY_STEP_MS, DELAY_CAP_MS);
}

function bumpFailure(
    store: ReturnType<typeof createBoundedRateLimitStore<AttemptState>>,
    key: string,
    maxFailures: number
): void {
    const state = store.peek(key) ?? freshState();
    state.failures += 1;
    if (state.failures >= maxFailures) {
        state.lockedUntil = now() + LOCKOUT_MS;
    }
    store.set(key, state);
}

export function recordLoginFailure(ip: string, account: string): void {
    const ipAlreadyLocked = isLocked(ipAttempts.peek(ip), now());
    bumpFailure(ipAttempts, ip, MAX_IP_FAILURES);
    if (account && !ipAlreadyLocked) {
        bumpFailure(accountAttempts, account, MAX_ACCOUNT_FAILURES);
    }
}

export function recordLoginSuccess(account: string): void {
    if (account) {
        accountAttempts.delete(account);
    }
}

export function loginRateLimitSizeForTests(): {
    accounts: number;
    ips: number;
} {
    return { accounts: accountAttempts.size(), ips: ipAttempts.size() };
}

export function resetLoginRateLimitForTests(): void {
    accountAttempts.clear();
    ipAttempts.clear();
}
