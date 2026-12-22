const revokedSessions = new Map<string, number>();

function nowSeconds(): number {
    return Math.floor(Date.now() / 1000);
}

function pruneExpired(): void {
    const now = nowSeconds();
    for (const [sid, expiresAt] of revokedSessions) {
        if (expiresAt <= now) {
            revokedSessions.delete(sid);
        }
    }
}

export function revokeSession(
    sid: string | undefined,
    expiresAt?: number
): void {
    if (!sid) {
        return;
    }
    pruneExpired();
    const fallbackExpiry = nowSeconds() + 12 * 60 * 60;
    revokedSessions.set(
        sid,
        typeof expiresAt === 'number' && expiresAt > nowSeconds()
            ? expiresAt
            : fallbackExpiry
    );
}

export function isSessionRevoked(sid: string | undefined): boolean {
    if (!sid) {
        return false;
    }
    pruneExpired();
    const expiresAt = revokedSessions.get(sid);
    return typeof expiresAt === 'number' && expiresAt > nowSeconds();
}

export function resetSessionRevocationForTests(): void {
    revokedSessions.clear();
}
