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

export function clientIp(req: {
    headers: Record<string, string | string[] | undefined>;
    socket?: { remoteAddress?: string };
}): string {
    const forwarded = req.headers['x-forwarded-for'];
    const raw = Array.isArray(forwarded) ? forwarded[0] : forwarded;
    if (raw) {
        return raw.split(',')[0]?.trim() || 'unknown';
    }
    return req.socket?.remoteAddress || 'unknown';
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
