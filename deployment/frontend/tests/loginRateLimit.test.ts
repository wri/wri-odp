import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
    loginRetryAfter,
    loginRateLimitSizeForTests,
    normalizeAccount,
    recordLoginFailure,
    recordLoginSuccess,
    resetLoginRateLimitForTests,
} from '../src/server/loginRateLimit';

describe('loginRateLimit', () => {
    beforeEach(() => {
        resetLoginRateLimitForTests();
    });

    afterEach(() => {
        vi.useRealTimers();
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

    it('does not allocate account entries while the IP is locked', () => {
        const ip = '203.0.113.12';
        for (let i = 0; i < 25; i += 1) {
            recordLoginFailure(ip, `probe-${i}`);
        }
        const before = loginRateLimitSizeForTests();
        expect(loginRetryAfter(ip, 'fresh-user')).toBeGreaterThan(0);
        recordLoginFailure(ip, 'fresh-user');
        expect(loginRateLimitSizeForTests().accounts).toBe(before.accounts);
    });

    it('bounds stored IP and account entries', () => {
        for (let i = 0; i < 4200; i += 1) {
            recordLoginFailure(`ip-${i}`, `user-${i}`);
        }
        const size = loginRateLimitSizeForTests();
        expect(size.ips).toBeLessThanOrEqual(4096);
        expect(size.accounts).toBeLessThanOrEqual(4096);
    });

    it('evicts expired account and IP entries', () => {
        vi.useFakeTimers();
        vi.setSystemTime(new Date('2026-01-01T00:00:00Z'));
        recordLoginFailure('203.0.113.13', 'stale-user');
        expect(loginRateLimitSizeForTests()).toEqual({
            accounts: 1,
            ips: 1,
        });

        vi.setSystemTime(new Date('2026-01-01T00:16:00Z'));
        for (let i = 0; i < 64; i += 1) {
            recordLoginFailure(`sweep-ip-${i}`, `sweep-user-${i}`);
        }
        expect(loginRateLimitSizeForTests().accounts).toBe(64);
        expect(loginRateLimitSizeForTests().ips).toBe(64);
        expect(loginRetryAfter('203.0.113.13', 'stale-user')).toBe(0);
    });
});
