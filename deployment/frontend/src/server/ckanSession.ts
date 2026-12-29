import type { CkanResponse } from '@/schema/ckan.schema';

export type CkanSessionStatus =
    | { state: 'active'; name: string; sysadmin: boolean }
    | { state: 'revoked' }
    | { state: 'unreachable' };

type SessionValidateResult = {
    name?: string;
    sysadmin?: boolean;
};

export function sysadminFromCkanSession(
    status: CkanSessionStatus
): boolean {
    return status.state === 'active' && status.sysadmin === true;
}

export const CKAN_SESSION_TIMEOUT_MS = 5000;

export async function checkCkanSession(
    apiKey: string,
    ckanUrl: string
): Promise<CkanSessionStatus> {
    try {
        const response = await fetch(
            `${ckanUrl}/api/3/action/user_session_validate`,
            {
                method: 'POST',
                headers: {
                    Authorization: apiKey,
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({}),
                signal: AbortSignal.timeout(CKAN_SESSION_TIMEOUT_MS),
            }
        );
        if (!response.ok) {
            return {
                state:
                    response.status === 401 || response.status === 403
                        ? 'revoked'
                        : 'unreachable',
            };
        }
        const payload = (await response.json()) as CkanResponse<SessionValidateResult>;
        if (payload.success !== true || typeof payload.result?.name !== 'string') {
            return { state: 'revoked' };
        }
        return {
            state: 'active',
            name: payload.result.name,
            sysadmin: payload.result.sysadmin === true,
        };
    } catch (error) {
        console.error('Failed to validate CKAN session token', error);
        return { state: 'unreachable' };
    }
}

export const CKAN_LOGOUT_TIMEOUT_MS = 5000;

export async function revokeCkanSessionToken(
    apiKey: string,
    ckanUrl: string
): Promise<void> {
    await fetch(`${ckanUrl}/api/3/action/user_logout`, {
        method: 'POST',
        headers: {
            Authorization: apiKey,
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({}),
        signal: AbortSignal.timeout(CKAN_LOGOUT_TIMEOUT_MS),
    });
}
