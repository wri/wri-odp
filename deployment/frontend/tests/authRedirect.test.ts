import { describe, expect, it, vi } from 'vitest';

vi.mock('@/env.mjs', () => ({
    env: { CKAN_URL: 'http://ckan.test', NEXTAUTH_SECRET: 'test-secret' },
}));

import { authOptions } from '@/server/auth';
import { safeAuthRedirect } from '../src/server/authRedirect';

const baseUrl = 'http://localhost:3000';

describe('safeAuthRedirect', () => {
    it('keeps same-origin absolute and relative callback URLs', () => {
        expect(
            safeAuthRedirect('http://localhost:3000/dashboard', baseUrl)
        ).toBe('http://localhost:3000/dashboard');
        expect(safeAuthRedirect('/dashboard', baseUrl)).toBe(
            'http://localhost:3000/dashboard'
        );
    });

    it('rejects a hostname that only shares the portal prefix', () => {
        expect(
            safeAuthRedirect(
                'http://localhost:3000.evil.example/phish',
                baseUrl
            )
        ).toBe('http://localhost:3000');
        expect(
            safeAuthRedirect('https://datasets.wri.org.evil.example/', 'https://datasets.wri.org')
        ).toBe('https://datasets.wri.org');
    });

    it('rejects userinfo URLs that browsers send to another host', () => {
        expect(
            safeAuthRedirect('http://localhost:3000@evil.example/', baseUrl)
        ).toBe('http://localhost:3000');
    });

    it('rejects protocol-relative, backslash, and off-origin URLs', () => {
        expect(safeAuthRedirect('//evil.example/phish', baseUrl)).toBe(
            'http://localhost:3000'
        );
        expect(safeAuthRedirect('/\\evil.example', baseUrl)).toBe(
            'http://localhost:3000'
        );
        expect(safeAuthRedirect('https://evil.example/', baseUrl)).toBe(
            'http://localhost:3000'
        );
        expect(safeAuthRedirect('javascript:alert(1)', baseUrl)).toBe(
            'http://localhost:3000'
        );
    });

    it('is the NextAuth redirect callback', async () => {
        const redirect = authOptions.callbacks!.redirect!;
        await expect(
            redirect({
                url: 'http://localhost:3000@evil.example/',
                baseUrl,
            })
        ).resolves.toBe('http://localhost:3000');
        await expect(
            redirect({ url: '/dashboard', baseUrl })
        ).resolves.toBe('http://localhost:3000/dashboard');
    });
});
