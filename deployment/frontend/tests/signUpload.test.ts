import { describe, expect, it } from 'vitest';
import {
    resolveUploadPath,
    uploadContentType,
    uploadExtension,
} from '../src/server/uploads/signUpload';

const ORG_ID = '550e8400-e29b-41d4-a716-446655440000';
const RESOURCE_ID = '6ba7b810-9dad-11d1-80b4-00c04fd430c8';

describe('resolveUploadPath', () => {
    it('allows group images and dataset files', () => {
        expect(resolveUploadPath('ckan/storage/uploads/group')).toEqual({
            kind: 'group-image',
            path: 'ckan/storage/uploads/group',
        });
        expect(
            resolveUploadPath(`${ORG_ID}/ckan/resources/${RESOURCE_ID}`)
        ).toMatchObject({
            kind: 'dataset',
            organizationId: ORG_ID,
            resourceId: RESOURCE_ID,
        });
        expect(resolveUploadPath(`ckan/resources/${RESOURCE_ID}`)).toMatchObject({
            kind: 'dataset',
            organizationId: null,
            resourceId: RESOURCE_ID,
        });
    });

    it('rejects caller-chosen prefixes', () => {
        const rejected = [
            '_downloads_cache/secret.csv',
            `_downloads_cache/${RESOURCE_ID}-2020-01-01.csv`,
            `${ORG_ID}/ckan/resources/${RESOURCE_ID}/../../_downloads_cache`,
            'ckan/storage/uploads/group/../secrets',
            'ckan/storage/uploads/group/extra',
            `resources/${RESOURCE_ID}`,
            '',
            null,
            `not-a-uuid/ckan/resources/${RESOURCE_ID}`,
        ];
        for (const filePath of rejected) {
            expect(resolveUploadPath(filePath)).toBeNull();
        }
    });
});

describe('uploadExtension', () => {
    it('keeps a data file extension', () => {
        expect(uploadExtension('forest.csv', 'dataset')).toBe('csv');
        expect(uploadExtension('photo.PNG', 'group-image')).toBe('png');
    });

    it('rejects active content and path characters', () => {
        expect(uploadExtension('page.html', 'dataset')).toBeNull();
        expect(uploadExtension('logo.svg', 'group-image')).toBeNull();
        expect(uploadExtension('file.csv/../../secret', 'dataset')).toBeNull();
        expect(uploadExtension('notes.txt', 'group-image')).toBeNull();
    });
});

describe('uploadContentType', () => {
    it('defaults an empty type and blocks html', () => {
        expect(uploadContentType('')).toBe('application/octet-stream');
        expect(uploadContentType('text/csv')).toBe('text/csv');
        expect(uploadContentType('text/html')).toBeNull();
        expect(uploadContentType('text/csv\r\nX: y')).toBeNull();
    });
});
