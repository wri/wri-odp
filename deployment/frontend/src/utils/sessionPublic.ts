import { type Session } from 'next-auth';

/**
 * Strip the CKAN API token before a session is serialized to the browser.
 * Server-side helpers keep using `getServerAuthSession`, which reattaches it.
 */
export function toPublicSession(session: Session | null): Session | null {
    if (!session?.user) {
        return session;
    }

    const { apikey: _apikey, ...user } = session.user;
    return {
        ...session,
        user: {
            ...user,
            apikey: '',
        },
    };
}
