import { createTRPCRouter, publicProcedure } from '@/server/api/trpc';
import { env } from '@/env.mjs';
import { z } from 'zod';
import { getSignedUrl } from '@aws-sdk/s3-request-presigner';
import { GetObjectCommand } from '@aws-sdk/client-s3';
import { TRPCError } from '@trpc/server';
import s3 from '@/server/s3';
import type { CkanResponse } from '@/schema/ckan.schema';
import {
    contentDisposition,
    resolvePresignRequest,
    resourceObjectKey,
} from '@/server/uploads/presignAccess';

export const uploadsRouter = createTRPCRouter({
    getPresignedUrl: publicProcedure
        .input(
            z.object({
                resourceId: z.string().optional(),
                key: z.string().optional(),
                filename: z.string().optional(),
            })
        )
        .query(async ({ input, ctx }) => {
            const decision = resolvePresignRequest({
                resourceId: input.resourceId,
                key: input.key,
                isAuthenticated: Boolean(ctx.session?.user),
                isMinio: env.S3_ACCESS_KEY_ID === 'minioadmin',
            });
            if (decision.type === 'error') {
                throw new TRPCError({ code: decision.code });
            }

            const objectKey =
                decision.type === 'resource'
                    ? await authorizedResourceKey(
                          decision.resourceId,
                          ctx.session?.user.apikey
                      )
                    : decision.key;

            const disposition = contentDisposition(input.filename);
            const signedUrl = await getSignedUrl(
                s3,
                new GetObjectCommand({
                    Bucket: env.S3_BUCKET_NAME,
                    Key: objectKey,
                    ...(disposition
                        ? { ResponseContentDisposition: disposition }
                        : {}),
                }),
                { expiresIn: 3600 }
            );
            return signedUrl;
        }),
});

function storedObjectKey(resource: {
    key?: unknown;
    extras?: unknown;
}): unknown {
    if (typeof resource?.key === 'string') return resource.key;
    const extras = resource?.extras;
    if (extras && typeof extras === 'object' && !Array.isArray(extras)) {
        const value = (extras as { key?: unknown }).key;
        if (typeof value === 'string') return value;
    }
    if (Array.isArray(extras)) {
        const match = extras.find(
            (extra) =>
                extra &&
                typeof extra === 'object' &&
                (extra as { key?: unknown }).key === 'key'
        ) as { value?: unknown } | undefined;
        return match?.value;
    }
    return undefined;
}

async function authorizedResourceKey(
    resourceId: string,
    apiKey: string | undefined
): Promise<string> {
    const headers: Record<string, string> = {
        'Content-Type': 'application/json',
    };
    if (apiKey) {
        headers.Authorization = apiKey;
    }

    let response: Response;
    try {
        response = await fetch(
            `${env.CKAN_URL}/api/3/action/resource_show?id=${encodeURIComponent(resourceId)}`,
            { headers }
        );
    } catch {
        throw new TRPCError({
            code: 'INTERNAL_SERVER_ERROR',
            message: 'Could not check access to this file',
        });
    }

    if (!response.ok) {
        throw new TRPCError({ code: 'NOT_FOUND' });
    }

    let body: CkanResponse<{ key?: unknown; extras?: unknown }>;
    try {
        body = (await response.json()) as CkanResponse<{
            key?: unknown;
            extras?: unknown;
        }>;
    } catch {
        throw new TRPCError({ code: 'NOT_FOUND' });
    }

    const key = body.success
        ? resourceObjectKey(storedObjectKey(body.result), resourceId)
        : null;
    if (!key) {
        throw new TRPCError({ code: 'NOT_FOUND' });
    }
    return key;
}
