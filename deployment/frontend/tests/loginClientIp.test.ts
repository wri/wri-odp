import { describe, expect, it } from 'vitest';
import {
    ckanLoginHeaders,
    currentClientIp,
    runWithClientIp,
} from '../src/server/loginClientIp';

describe('loginClientIp', () => {
    it('forwards a validated client IP to CKAN login', () => {
        expect(ckanLoginHeaders('203.0.113.40')).toEqual({
            'Content-Type': 'application/json',
            'X-Forwarded-For': '203.0.113.40',
        });
    });

    it('omits the forwarded header when the client IP is unknown', () => {
        expect(ckanLoginHeaders('unknown')).toEqual({
            'Content-Type': 'application/json',
        });
    });

    it('exposes the request IP to NextAuth login callbacks', () => {
        const seen = runWithClientIp('203.0.113.41', () => currentClientIp());
        expect(seen).toBe('203.0.113.41');
        expect(currentClientIp()).toBeUndefined();
    });
});
