import { createBoundedRateLimitStore } from '@/server/boundedRateLimitStore';

type RequestState = {
    count: number;
    windowStart: number;
    lockedUntil: number;
};

const MAX_EMAIL_REQUESTS = 3;
const MAX_IP_REQUESTS = 10;
const WINDOW_MS = 15 * 60 * 1000;
const LOCKOUT_MS = 15 * 60 * 1000;

const emailRequests = createBoundedRateLimitStore<RequestState>(WINDOW_MS);
const ipRequests = createBoundedRateLimitStore<RequestState>(WINDOW_MS);

export const RESET_LOCKOUT_MESSAGE =
    'Too many password reset requests. Try again later.';

function now(): number {
    return Date.now();
}

function freshState(): RequestState {
    return { count: 0, windowStart: now(), lockedUntil: 0 };
}

function isLocked(state: RequestState | undefined, ts: number): boolean {
    return Boolean(state && state.lockedUntil > ts);
}

export function resetRetryAfter(ip: string, email: string): number {
    const ts = now();
    const ipState = ipRequests.peek(ip);
    if (ipState && isLocked(ipState, ts)) {
        return Math.ceil((ipState.lockedUntil - ts) / 1000);
    }
    const emailState = email ? emailRequests.peek(email) : undefined;
    const lockedUntil = Math.max(
        ipState?.lockedUntil ?? 0,
        emailState?.lockedUntil ?? 0
    );
    if (lockedUntil > ts) {
        return Math.ceil((lockedUntil - ts) / 1000);
    }
    return 0;
}

function bumpRequest(
    store: ReturnType<typeof createBoundedRateLimitStore<RequestState>>,
    key: string,
    maxRequests: number
): void {
    const state = store.peek(key) ?? freshState();
    state.count += 1;
    if (state.count >= maxRequests) {
        state.lockedUntil = now() + LOCKOUT_MS;
    }
    store.set(key, state);
}

export function recordResetRequest(ip: string, email: string): void {
    const ipAlreadyLocked = isLocked(ipRequests.peek(ip), now());
    bumpRequest(ipRequests, ip, MAX_IP_REQUESTS);
    if (email && !ipAlreadyLocked) {
        bumpRequest(emailRequests, email, MAX_EMAIL_REQUESTS);
    }
}

export function resetRateLimitSizeForTests(): {
    emails: number;
    ips: number;
} {
    return { emails: emailRequests.size(), ips: ipRequests.size() };
}

export function resetResetRateLimitForTests(): void {
    emailRequests.clear();
    ipRequests.clear();
}
