import { beforeEach, describe, expect, it } from 'vitest';
import {
    isSessionRevoked,
    resetSessionRevocationForTests,
    revokeSession,
} from '../src/server/sessionRevocation';

describe('sessionRevocation', () => {
    beforeEach(() => {
        resetSessionRevocationForTests();
    });

    it('marks a session id as revoked until it expires', () => {
        const sid = 'session-1';
        expect(isSessionRevoked(sid)).toBe(false);
        revokeSession(sid, Math.floor(Date.now() / 1000) + 60);
        expect(isSessionRevoked(sid)).toBe(true);
    });

    it('ignores missing session ids', () => {
        revokeSession(undefined);
        expect(isSessionRevoked(undefined)).toBe(false);
    });
});
