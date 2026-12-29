import { describe, expect, it } from 'vitest';
import { type Session } from 'next-auth';
import { toPublicSession } from '../src/utils/sessionPublic';

const sessionWithToken = {
    expires: '2099-01-01T00:00:00.000Z',
    user: {
        id: 'user-1',
        email: 'user@example.com',
        username: 'user',
        name: 'User',
        image: '',
        sysadmin: false,
        apikey: 'ckan-secret-token',
    },
} as Session;

describe('toPublicSession', () => {
    it('removes the CKAN API token from the client-visible session', () => {
        const publicSession = toPublicSession(sessionWithToken);

        expect(publicSession?.user.apikey).toBe('');
        expect(publicSession?.user.id).toBe('user-1');
        expect(JSON.stringify(publicSession)).not.toContain('ckan-secret-token');
    });

    it('returns null when there is no session', () => {
        expect(toPublicSession(null)).toBeNull();
    });
});
