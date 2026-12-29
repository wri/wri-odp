import { describe, expect, it } from 'vitest';
import { isUnauthorizedSessionError } from '../src/utils/sessionAuthError';

describe('isUnauthorizedSessionError', () => {
    it('treats a missing NextAuth session as a sign-out trigger', () => {
        expect(
            isUnauthorizedSessionError({
                data: { code: 'UNAUTHORIZED' },
                message: 'UNAUTHORIZED',
            })
        ).toBe(true);
    });

    it('ignores CKAN permission errors from a still-valid login', () => {
        expect(
            isUnauthorizedSessionError({
                data: {
                    code: 'INTERNAL_SERVER_ERROR',
                    stack: 'Error: Access denied: You must be logged in to access the notifications.',
                },
                message:
                    'Access denied: You must be logged in to access the notifications.',
            })
        ).toBe(false);
    });

    it('ignores successful query results', () => {
        expect(isUnauthorizedSessionError({ count: 0 })).toBe(false);
        expect(isUnauthorizedSessionError(null)).toBe(false);
    });
});
