import type { AwsS3UploadParameters } from '@uppy/aws-s3';
import type { Meta, UppyFile } from '@uppy/core';

export async function getUploadParameters(
    file: UppyFile<Meta, Record<string, unknown>>,
    filePath?: string,
    onKey?: (key: string) => void,
    packageId?: string | null
) {
    const contentType = file.type || 'application/octet-stream';
    const response = await fetch('/api/sign-s3', {
        method: 'POST',
        headers: {
            accept: 'application/json',
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({
            filename: file.name,
            filePath: filePath ?? null,
            contentType,
            packageId: packageId ?? null,
        }),
    });
    if (!response.ok)
        throw new Error('Unsuccessful request', { cause: response });

    // eslint-disable-next-line @typescript-eslint/no-unsafe-assignment
    const data: { url: string; method: 'PUT'; key: string } =
        await response.json();

    // Let the caller know the exact S3 key before upload starts
    if (data.key) onKey?.(data.key);

    // Return an object in the correct shape.
    const object: AwsS3UploadParameters = {
        method: data.method,
        url: data.url,
        fields: {}, // For presigned PUT uploads, this should be left empty.
        // Provide content type header required by S3
        headers: {
            'Content-Type': contentType,
        },
    };
    return object;
}
