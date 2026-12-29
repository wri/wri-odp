type AuthErrorLike = {
    data?: { code?: string } | null;
    error?: { data?: { code?: string } | null; message?: string } | null;
    shape?: { data?: { code?: string } | null } | null;
    message?: string;
};

/**
 * True only when tRPC reports that the NextAuth session is missing.
 * CKAN "Access denied" messages are permission failures and must not
 * sign the browser out of a still-valid login.
 */
export function isUnauthorizedSessionError(response: unknown): boolean {
    if (!response || typeof response !== 'object') {
        return false;
    }

    const error = response as AuthErrorLike;
    return (
        error.data?.code === 'UNAUTHORIZED' ||
        error.error?.data?.code === 'UNAUTHORIZED' ||
        error.shape?.data?.code === 'UNAUTHORIZED'
    );
}
