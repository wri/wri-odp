/**
 * Decides which object, if any, uploads.getPresignedUrl may sign.
 * Dataset files are authorized later with CKAN resource_show. A raw key is
 * only accepted for a group image the signed-in uploader just stored.
 */

const RESOURCE_ID = /^[A-Za-z0-9_-]{1,128}$/;
const GROUP_IMAGE_KEY =
    /^(?:ckan\/)?storage\/uploads\/group\/[A-Za-z0-9][A-Za-z0-9_-]{0,127}\.[A-Za-z0-9]{1,16}$/;

export type PresignTarget =
    | { type: 'resource'; resourceId: string }
    | { type: 'group-image'; key: string };

export type PresignRejection = {
    type: 'error';
    code: 'BAD_REQUEST' | 'UNAUTHORIZED' | 'FORBIDDEN';
};

export function resolvePresignRequest(input: {
    resourceId?: string;
    key?: string;
    isAuthenticated: boolean;
    isMinio: boolean;
}): PresignTarget | PresignRejection {
    const resourceId = input.resourceId?.trim();
    if (resourceId) {
        if (!RESOURCE_ID.test(resourceId)) {
            return { type: 'error', code: 'BAD_REQUEST' };
        }
        return { type: 'resource', resourceId };
    }

    if (!input.key?.trim()) {
        return { type: 'error', code: 'BAD_REQUEST' };
    }
    if (!input.isAuthenticated) {
        return { type: 'error', code: 'UNAUTHORIZED' };
    }
    const key = groupImageObjectKey(input.key, input.isMinio);
    if (!key) {
        return { type: 'error', code: 'FORBIDDEN' };
    }
    return { type: 'group-image', key };
}

export function resourceObjectKey(key: unknown): string | null {
    if (typeof key !== 'string') return null;
    const trimmed = key.trim();
    if (!trimmed || trimmed.length > 1024) return null;
    if (trimmed.startsWith('/') || trimmed.includes('://')) return null;
    if (trimmed === '_downloads_cache' || trimmed.startsWith('_downloads_cache/')) {
        return null;
    }
    if (/[\u0000-\u001F\u007F\\]/.test(trimmed)) return null;
    const parts = trimmed.split('/');
    if (parts.some((part) => part === '' || part === '.' || part === '..')) {
        return null;
    }
    return trimmed;
}

export function contentDisposition(filename: string | undefined): string | undefined {
    if (!filename) return undefined;
    const cleaned = filename
        .replace(/[\u0000-\u001F\u007F"\\/]/g, '_')
        .replace(/[^\w.\- ()]+/g, '_')
        .trim()
        .slice(0, 180);
    if (!cleaned) return undefined;
    return `attachment; filename="${cleaned}"`;
}

function groupImageObjectKey(key: string, isMinio: boolean): string | null {
    const normalized = normalizeKey(key);
    if (!normalized) return null;
    if (GROUP_IMAGE_KEY.test(normalized)) return normalized;
    if (!isMinio) return null;
    const withoutBucket = normalized.split('/').slice(1).join('/');
    return GROUP_IMAGE_KEY.test(withoutBucket) ? withoutBucket : null;
}

function normalizeKey(key: string): string | null {
    const trimmed = key.trim();
    if (!trimmed || /[\u0000-\u001F\u007F\\]/.test(trimmed)) return null;
    const parts = trimmed.split('/');
    if (parts.some((part) => part === '.' || part === '..')) return null;
    const collapsed = parts.filter((part) => part.length > 0);
    if (collapsed.length === 0) return null;
    return collapsed.join('/');
}
