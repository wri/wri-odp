import { beforeEach, describe, expect, it } from 'vitest';
import {
    loginRetryAfter,
    normalizeAccount,
    recordLoginFailure,
    recordLoginSuccess,
    resetLoginRateLimitForTests,
} from '../src/server/loginRateLimit';

describe('loginRateLimit', () => {
    beforeEach(() => {
        resetLoginRateLimitForTests();
    });

    it('normalizes account identifiers', () => {
        expect(normalizeAccount('  Admin@WRI.ORG ')).toBe('admin@wri.org');
    });

    it('locks an account after five failures', () => {
        const ip = '203.0.113.10';
        const account = 'probe-user';
        for (let i = 0; i < 5; i += 1) {
            expect(loginRetryAfter(ip, account)).toBe(0);
            recordLoginFailure(ip, account);
        }
        expect(loginRetryAfter(ip, account)).toBeGreaterThan(0);
    });

    it('clears the account lock after a successful login', () => {
        const ip = '203.0.113.11';
        const account = 'probe-user';
        for (let i = 0; i < 5; i += 1) {
            recordLoginFailure(ip, account);
        }
        recordLoginSuccess(account);
        expect(loginRetryAfter(ip, account)).toBe(0);
    });
});
