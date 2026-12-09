/**
 * Allow-list for keys /api/sign-s3 may sign with the server's bucket
 * credentials. Callers only upload group images and dataset files.
 */

const ID =
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const EXTENSION = /^[a-z0-9]{1,16}$/;
const CONTENT_TYPE = /^[a-z0-9!#$&^_.+-]+\/[a-z0-9!#$&^_.+-]+$/;

const BLOCKED_EXTENSIONS = new Set([
    'html',
    'htm',
    'xhtml',
    'svg',
    'js',
    'mjs',
    'jsx',
    'exe',
    'dll',
    'bat',
    'cmd',
    'sh',
    'php',
    'asp',
    'aspx',
    'jsp',
]);

const BLOCKED_CONTENT_TYPES = new Set([
    'text/html',
    'application/xhtml+xml',
    'image/svg+xml',
    'text/javascript',
    'application/javascript',
    'application/x-httpd-php',
]);

const IMAGE_EXTENSIONS = new Set([
    'jpg',
    'jpeg',
    'png',
    'gif',
    'webp',
    'avif',
    'bmp',
    'tif',
    'tiff',
]);

export type UploadPath =
    | { kind: 'group-image'; path: string }
    | {
          kind: 'dataset';
          organizationId: string | null;
          resourceId: string;
          path: string;
      };

export function resolveUploadPath(filePath: unknown): UploadPath | null {
    if (typeof filePath !== 'string') return null;
    if (filePath === 'ckan/storage/uploads/group') {
        return { kind: 'group-image', path: filePath };
    }

    const dataset = /^ckan\/resources\/([^/]+)$/.exec(filePath);
    if (dataset?.[1] && ID.test(dataset[1])) {
        return {
            kind: 'dataset',
            organizationId: null,
            resourceId: dataset[1],
            path: filePath,
        };
    }

    const orgDataset = /^([^/]+)\/ckan\/resources\/([^/]+)$/.exec(filePath);
    if (
        orgDataset?.[1] &&
        orgDataset[2] &&
        ID.test(orgDataset[1]) &&
        ID.test(orgDataset[2])
    ) {
        return {
            kind: 'dataset',
            organizationId: orgDataset[1],
            resourceId: orgDataset[2],
            path: filePath,
        };
    }

    return null;
}

export function uploadExtension(
    filename: unknown,
    kind: UploadPath['kind']
): string | null {
    if (typeof filename !== 'string' || filename.length === 0 || filename.length > 255) {
        return null;
    }
    const extension = filename.split('.').pop()?.toLowerCase() ?? '';
    if (!EXTENSION.test(extension) || BLOCKED_EXTENSIONS.has(extension)) {
        return null;
    }
    if (kind === 'group-image' && !IMAGE_EXTENSIONS.has(extension)) {
        return null;
    }
    return extension;
}

export function uploadName(filename: string): string | null {
    const base = filename.split('.')[0] ?? '';
    if (!base || base.length > 240) return null;
    return base;
}

export function uploadContentType(contentType: unknown): string | null {
    const value =
        typeof contentType === 'string' && contentType.trim()
            ? contentType.trim().toLowerCase()
            : 'application/octet-stream';
    if (value.length > 128 || !CONTENT_TYPE.test(value)) return null;
    if (BLOCKED_CONTENT_TYPES.has(value)) return null;
    return value;
}

export function isSafeId(value: unknown): value is string {
    return typeof value === 'string' && ID.test(value);
}
