import { beforeEach, describe, expect, it } from 'vitest';
import {
    recordResetRequest,
    resetResetRateLimitForTests,
    resetRetryAfter,
} from '../src/server/resetRateLimit';
import { normalizeAccount } from '../src/server/loginRateLimit';

describe('resetRateLimit', () => {
    beforeEach(() => {
        resetResetRateLimitForTests();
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
});
