export type TimedState = {
    windowStart: number;
    lockedUntil: number;
};

const DEFAULT_MAX_KEYS = 4096;
const SWEEP_EVERY = 64;

export function createBoundedRateLimitStore<T extends TimedState>(
    windowMs: number,
    maxKeys = DEFAULT_MAX_KEYS
) {
    const store = new Map<string, T>();
    let ops = 0;

    function expiryOf(state: T): number {
        return state.lockedUntil > 0
            ? state.lockedUntil
            : state.windowStart + windowMs;
    }

    function purgeExpired(ts = Date.now()): void {
        for (const [key, state] of store) {
            if (expiryOf(state) <= ts) {
                store.delete(key);
            }
        }
    }

    function enforceLimit(): void {
        if (store.size <= maxKeys) {
            return;
        }
        purgeExpired();
        const overflow = store.size - maxKeys;
        if (overflow <= 0) {
            return;
        }
        const oldest = [...store.entries()]
            .sort((left, right) => expiryOf(left[1]) - expiryOf(right[1]))
            .slice(0, overflow);
        for (const [key] of oldest) {
            store.delete(key);
        }
    }

    function maybeSweep(): void {
        ops += 1;
        if (ops % SWEEP_EVERY === 0) {
            purgeExpired();
        }
        enforceLimit();
    }

    return {
        peek(key: string): T | undefined {
            const current = store.get(key);
            if (!current) {
                return undefined;
            }
            if (expiryOf(current) <= Date.now()) {
                store.delete(key);
                return undefined;
            }
            return current;
        },
        set(key: string, state: T): void {
            store.set(key, state);
            maybeSweep();
        },
        delete(key: string): void {
            store.delete(key);
        },
        clear(): void {
            store.clear();
            ops = 0;
        },
        size(): number {
            return store.size;
        },
    };
}
