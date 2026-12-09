import type { NextApiRequest, NextApiResponse } from 'next';
import { randomBytes } from 'crypto';
import { PutObjectCommand } from '@aws-sdk/client-s3';
import { getSignedUrl } from '@aws-sdk/s3-request-presigner';
import { env } from '@/env.mjs';
import s3 from '@/server/s3';
import { getServerAuthSession } from '@/server/auth';
import { slugify } from '@/utils/slugify';
import type { CkanResponse } from '@/schema/ckan.schema';
import {
    isSafeId,
    resolveUploadPath,
    uploadContentType,
    uploadExtension,
    uploadName,
    type UploadPath,
} from '@/server/uploads/signUpload';

export default async function handler(
    req: NextApiRequest,
    res: NextApiResponse
) {
    if (req.method !== 'POST') {
        res.setHeader('Allow', 'POST');
        return res.status(405).json({ error: 'Method not allowed' });
    }

    const session = await getServerAuthSession({ req, res });
    if (!session?.user?.apikey) {
        return res.status(401).json({ error: 'Unauthorized' });
    }

    const body = readBody(req);
    if (!body) {
        return res.status(400).json({ error: 'Invalid body' });
    }

    const upload = resolveUploadPath(body.filePath);
    if (!upload) {
        return res.status(403).json({ error: 'Upload path is not allowed' });
    }

    const extension = uploadExtension(body.filename, upload.kind);
    const name = typeof body.filename === 'string' ? uploadName(body.filename) : null;
    const contentType = uploadContentType(body.contentType);
    if (!extension || !name || !contentType) {
        return res.status(400).json({ error: 'Invalid file' });
    }

    let slug: string;
    try {
        slug = slugify(name);
    } catch {
        return res.status(400).json({ error: 'Invalid file' });
    }
    if (!slug) {
        return res.status(400).json({ error: 'Invalid file' });
    }

    const packageId = isSafeId(body.packageId) ? body.packageId : null;
    if (
        upload.kind === 'dataset' &&
        !session.user.sysadmin &&
        !(await canUploadDataset(upload, packageId, session.user.apikey, session.user.id))
    ) {
        return res.status(403).json({ error: 'Upload path is not allowed' });
    }

    const suffix = randomBytes(4).toString('hex');
    const storagePath =
        env.S3_ACCESS_KEY_ID === 'minioadmin'
            ? upload.path.replace('ckan/', '')
            : upload.path;
    const fullKey = `${storagePath}/${slug}-${suffix}.${extension}`;

    const signedUrl = await getSignedUrl(
        s3,
        new PutObjectCommand({
            Bucket: env.S3_BUCKET_NAME,
            Key: fullKey,
            ContentType: contentType,
        }),
        { expiresIn: 3600 }
    );

    res.setHeader('Cache-Control', 'no-store');
    return res.status(200).json({
        url: signedUrl,
        method: 'PUT',
        key: fullKey,
    });
}

function readBody(req: NextApiRequest): {
    filePath?: unknown;
    filename?: unknown;
    contentType?: unknown;
    packageId?: unknown;
} | null {
    try {
        const raw: unknown = req.body;
        const value: unknown =
            typeof raw === 'string' ? JSON.parse(raw) : raw;
        if (!value || typeof value !== 'object' || Array.isArray(value)) {
            return null;
        }
        return value;
    } catch {
        return null;
    }
}

async function canUploadDataset(
    upload: Extract<UploadPath, { kind: 'dataset' }>,
    packageId: string | null,
    apiKey: string,
    userId: string
): Promise<boolean> {
    if (!upload.organizationId) {
        return true;
    }
    if (await userCanCreateInOrganization(upload.organizationId, apiKey, userId)) {
        return true;
    }
    if (!packageId) return false;
    return userCanEditPackage(packageId, upload.organizationId, apiKey, userId);
}

async function userCanCreateInOrganization(
    organizationId: string,
    apiKey: string,
    userId: string
): Promise<boolean> {
    const body = await ckan<{ id?: string }[]>(
        'organization_list_for_user',
        apiKey,
        { id: userId, permission: 'create_dataset' }
    );
    return (
        body?.success === true &&
        Array.isArray(body.result) &&
        body.result.some((org) => org?.id === organizationId)
    );
}

async function userCanEditPackage(
    packageId: string,
    organizationId: string,
    apiKey: string,
    userId: string
): Promise<boolean> {
    const dataset = await ckan<{
        owner_org?: string;
        creator_user_id?: string;
    }>('package_show', apiKey, undefined, packageId);
    if (!dataset?.success || dataset.result?.owner_org !== organizationId) {
        return false;
    }
    if (dataset.result.creator_user_id === userId) return true;

    const collaborators = await ckan<{ id?: string; capacity?: string }[]>(
        'package_collaborator_list_wri',
        apiKey,
        undefined,
        packageId
    );
    return (
        collaborators?.success === true &&
        Array.isArray(collaborators.result) &&
        collaborators.result.some(
            (collaborator) =>
                collaborator?.id === userId &&
                (collaborator.capacity === 'admin' ||
                    collaborator.capacity === 'editor')
        )
    );
}

async function ckan<T>(
    action: string,
    apiKey: string,
    payload?: Record<string, string>,
    id?: string
): Promise<CkanResponse<T> | null> {
    try {
        const url = new URL(`${env.CKAN_URL}/api/3/action/${action}`);
        if (id) url.searchParams.set('id', id);
        const response = await fetch(url, {
            method: payload ? 'POST' : 'GET',
            headers: {
                Authorization: apiKey,
                ...(payload ? { 'Content-Type': 'application/json' } : {}),
            },
            body: payload ? JSON.stringify(payload) : undefined,
        });
        if (!response.ok) return null;
        return (await response.json()) as CkanResponse<T>;
    } catch {
        return null;
    }
}
