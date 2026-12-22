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

const accountAttempts = new Map<string, AttemptState>();
const ipAttempts = new Map<string, AttemptState>();

export const LOGIN_LOCKOUT_MESSAGE =
    'Too many login attempts. Try again later.';

function now(): number {
    return Date.now();
}

function freshState(): AttemptState {
    return { failures: 0, windowStart: now(), lockedUntil: 0 };
}

function getState(store: Map<string, AttemptState>, key: string): AttemptState {
    const current = store.get(key);
    const ts = now();
    if (!current) {
        const created = freshState();
        store.set(key, created);
        return created;
    }
    if (current.lockedUntil && current.lockedUntil <= ts) {
        const reset = freshState();
        store.set(key, reset);
        return reset;
    }
    if (!current.lockedUntil && ts - current.windowStart > WINDOW_MS) {
        const reset = freshState();
        store.set(key, reset);
        return reset;
    }
    return current;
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
    const ipState = getState(ipAttempts, ip);
    const accountState = account
        ? getState(accountAttempts, account)
        : freshState();
    const lockedUntil = Math.max(ipState.lockedUntil, accountState.lockedUntil);
    if (lockedUntil > ts) {
        return Math.ceil((lockedUntil - ts) / 1000);
    }
    return 0;
}

export function loginFailureDelayMs(ip: string, account: string): number {
    const ipState = getState(ipAttempts, ip);
    const accountFailures = account
        ? getState(accountAttempts, account).failures
        : 0;
    const failures = Math.max(ipState.failures, accountFailures);
    if (failures < DELAY_AFTER) {
        return 0;
    }
    return Math.min((failures - DELAY_AFTER + 1) * DELAY_STEP_MS, DELAY_CAP_MS);
}

function bumpFailure(
    store: Map<string, AttemptState>,
    key: string,
    maxFailures: number
): void {
    const state = getState(store, key);
    state.failures += 1;
    if (state.failures >= maxFailures) {
        state.lockedUntil = now() + LOCKOUT_MS;
    }
    store.set(key, state);
}

export function recordLoginFailure(ip: string, account: string): void {
    bumpFailure(ipAttempts, ip, MAX_IP_FAILURES);
    if (account) {
        bumpFailure(accountAttempts, account, MAX_ACCOUNT_FAILURES);
    }
}

export function recordLoginSuccess(account: string): void {
    if (account) {
        accountAttempts.delete(account);
    }
}

export function resetLoginRateLimitForTests(): void {
    accountAttempts.clear();
    ipAttempts.clear();
}
