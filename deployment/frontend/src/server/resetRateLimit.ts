type RequestState = {
    count: number;
    windowStart: number;
    lockedUntil: number;
};

const MAX_EMAIL_REQUESTS = 3;
const MAX_IP_REQUESTS = 10;
const WINDOW_MS = 15 * 60 * 1000;
const LOCKOUT_MS = 15 * 60 * 1000;

const emailRequests = new Map<string, RequestState>();
const ipRequests = new Map<string, RequestState>();

export const RESET_LOCKOUT_MESSAGE =
    'Too many password reset requests. Try again later.';

function now(): number {
    return Date.now();
}

function freshState(): RequestState {
    return { count: 0, windowStart: now(), lockedUntil: 0 };
}

function getState(store: Map<string, RequestState>, key: string): RequestState {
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

export function resetRetryAfter(ip: string, email: string): number {
    const ts = now();
    const ipState = getState(ipRequests, ip);
    const emailState = email ? getState(emailRequests, email) : freshState();
    const lockedUntil = Math.max(ipState.lockedUntil, emailState.lockedUntil);
    if (lockedUntil > ts) {
        return Math.ceil((lockedUntil - ts) / 1000);
    }
    return 0;
}

function bumpRequest(
    store: Map<string, RequestState>,
    key: string,
    maxRequests: number
): void {
    const state = getState(store, key);
    state.count += 1;
    if (state.count >= maxRequests) {
        state.lockedUntil = now() + LOCKOUT_MS;
    }
    store.set(key, state);
}

export function recordResetRequest(ip: string, email: string): void {
    bumpRequest(ipRequests, ip, MAX_IP_REQUESTS);
    if (email) {
        bumpRequest(emailRequests, email, MAX_EMAIL_REQUESTS);
    }
}

export function resetResetRateLimitForTests(): void {
    emailRequests.clear();
    ipRequests.clear();
}
