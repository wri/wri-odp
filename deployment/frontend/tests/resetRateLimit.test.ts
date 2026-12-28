import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
    recordResetRequest,
    resetRateLimitSizeForTests,
    resetResetRateLimitForTests,
    resetRetryAfter,
} from '../src/server/resetRateLimit';
import { normalizeAccount } from '../src/server/loginRateLimit';

describe('resetRateLimit', () => {
    beforeEach(() => {
        resetResetRateLimitForTests();
    });

    afterEach(() => {
        vi.useRealTimers();
    });

    it('locks an email after three reset requests', () => {
        const ip = '203.0.113.20';
        const email = normalizeAccount('Probe@Example.COM');
        for (let i = 0; i < 3; i += 1) {
            expect(resetRetryAfter(ip, email)).toBe(0);
            recordResetRequest(ip, email);
        }
        expect(resetRetryAfter(ip, email)).toBeGreaterThan(0);
    });

    it('locks an IP after ten reset requests across emails', () => {
        const ip = '203.0.113.21';
        for (let i = 0; i < 10; i += 1) {
            const email = `probe-${i}@example.com`;
            expect(resetRetryAfter(ip, email)).toBe(0);
            recordResetRequest(ip, email);
        }
        expect(resetRetryAfter(ip, 'another@example.com')).toBeGreaterThan(0);
    });

    it('does not allocate email entries while the IP is locked', () => {
        const ip = '203.0.113.22';
        for (let i = 0; i < 10; i += 1) {
            recordResetRequest(ip, `probe-${i}@example.com`);
        }
        const before = resetRateLimitSizeForTests();
        expect(resetRetryAfter(ip, 'fresh@example.com')).toBeGreaterThan(0);
        recordResetRequest(ip, 'fresh@example.com');
        expect(resetRateLimitSizeForTests().emails).toBe(before.emails);
    });

    it('bounds stored IP and email entries', () => {
        for (let i = 0; i < 4200; i += 1) {
            recordResetRequest(`ip-${i}`, `user-${i}@example.com`);
        }
        const size = resetRateLimitSizeForTests();
        expect(size.ips).toBeLessThanOrEqual(4096);
        expect(size.emails).toBeLessThanOrEqual(4096);
    });

    it('evicts expired email and IP entries', () => {
        vi.useFakeTimers();
        vi.setSystemTime(new Date('2026-01-01T00:00:00Z'));
        recordResetRequest('203.0.113.23', 'stale@example.com');
        expect(resetRateLimitSizeForTests()).toEqual({ emails: 1, ips: 1 });

        vi.setSystemTime(new Date('2026-01-01T00:16:00Z'));
        for (let i = 0; i < 64; i += 1) {
            recordResetRequest(`sweep-ip-${i}`, `sweep-${i}@example.com`);
        }
        expect(resetRateLimitSizeForTests().emails).toBe(64);
        expect(resetRateLimitSizeForTests().ips).toBe(64);
        expect(resetRetryAfter('203.0.113.23', 'stale@example.com')).toBe(0);
    });
});
