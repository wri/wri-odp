import { describe, expect, it } from 'vitest';
import { LOGIN_LOCKOUT_MESSAGE } from '../src/server/loginRateLimit';
import { nextAuthErrorUrl } from '../src/server/nextAuthErrorUrl';

describe('nextAuthErrorUrl', () => {
    it('returns an absolute URL that NextAuth can parse for the lockout error', () => {
        const url = nextAuthErrorUrl(
            'http://localhost:3000',
            LOGIN_LOCKOUT_MESSAGE
        );

        expect(() => new URL(url)).not.toThrow();
        expect(new URL(url).searchParams.get('error')).toBe(
            LOGIN_LOCKOUT_MESSAGE
        );
    });

    it('adds https when the base host has no protocol', () => {
        const url = nextAuthErrorUrl(
            'odp.example',
            LOGIN_LOCKOUT_MESSAGE
        );

        expect(url.startsWith('https://odp.example/')).toBe(true);
        expect(new URL(url).searchParams.get('error')).toBe(
            LOGIN_LOCKOUT_MESSAGE
        );
    });
});
