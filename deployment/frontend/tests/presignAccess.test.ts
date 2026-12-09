import { describe, expect, it } from 'vitest';
import {
    contentDisposition,
    resolvePresignRequest,
    resourceObjectKey,
} from '../src/server/uploads/presignAccess';

const RESOURCE_ID = '550e8400-e29b-41d4-a716-446655440000';
const GROUP_KEY = 'ckan/storage/uploads/group/forest-ab12cd.png';

describe('resolvePresignRequest', () => {
    it('authorizes a dataset download by resource id and ignores the key', () => {
        expect(
            resolvePresignRequest({
                resourceId: RESOURCE_ID,
                key: `_downloads_cache/${RESOURCE_ID}-2020-01-01.csv`,
                isAuthenticated: false,
                isMinio: false,
            })
        ).toEqual({ type: 'resource', resourceId: RESOURCE_ID });
    });

    it('rejects a caller-supplied object key', () => {
        expect(
            resolvePresignRequest({
                key: `_downloads_cache/${RESOURCE_ID}-2020-01-01.CSV`,
                isAuthenticated: false,
                isMinio: false,
            })
        ).toEqual({ type: 'error', code: 'UNAUTHORIZED' });

        expect(
            resolvePresignRequest({
                key: `org/ckan/resources/${RESOURCE_ID}/file.csv`,
                isAuthenticated: true,
                isMinio: false,
            })
        ).toEqual({ type: 'error', code: 'FORBIDDEN' });
    });

    it('allows a signed-in user to preview a group image they uploaded', () => {
        expect(
            resolvePresignRequest({
                key: GROUP_KEY,
                isAuthenticated: true,
                isMinio: false,
            })
        ).toEqual({ type: 'group-image', key: GROUP_KEY });
    });

    it('allows filenames the uploader produces from a leading symbol or a long name', () => {
        const hyphenated = 'ckan/storage/uploads/group/-logo-ab12cd34.png';
        const longName = `ckan/storage/uploads/group/${'a'.repeat(120)}-ab12cd34.png`;
        expect(
            resolvePresignRequest({
                key: hyphenated,
                isAuthenticated: true,
                isMinio: false,
            })
        ).toEqual({ type: 'group-image', key: hyphenated });
        expect(
            resolvePresignRequest({
                key: longName,
                isAuthenticated: true,
                isMinio: false,
            })
        ).toEqual({ type: 'group-image', key: longName });
    });

    it('allows the local upload prefix without the ckan segment', () => {
        const key = 'storage/uploads/group/forest-ab12cd.png';
        expect(
            resolvePresignRequest({
                key,
                isAuthenticated: true,
                isMinio: false,
            })
        ).toEqual({ type: 'group-image', key });
    });

    it('drops the bucket segment from a local group-image path', () => {
        expect(
            resolvePresignRequest({
                key: `ckan-dev/${GROUP_KEY}`,
                isAuthenticated: true,
                isMinio: true,
            })
        ).toEqual({ type: 'group-image', key: GROUP_KEY });
    });

    it('rejects traversal inside the group prefix', () => {
        expect(
            resolvePresignRequest({
                key: 'ckan/storage/uploads/group/../../_downloads_cache/secret.csv',
                isAuthenticated: true,
                isMinio: false,
            })
        ).toEqual({ type: 'error', code: 'FORBIDDEN' });
    });
});

describe('resourceObjectKey', () => {
    it('keeps a key in this resource storage path', () => {
        const key = `org/ckan/resources/${RESOURCE_ID}/trees-ab12cd.csv`;
        expect(resourceObjectKey(key, RESOURCE_ID)).toBe(key);
        expect(resourceObjectKey(`resources/${RESOURCE_ID}/trees-ab12cd.csv`, RESOURCE_ID)).toBe(
            `resources/${RESOURCE_ID}/trees-ab12cd.csv`
        );
    });

    it('keeps filenames the uploader generates from a leading symbol or a long name', () => {
        const hyphenated = `org/ckan/resources/${RESOURCE_ID}/-logo-ab12cd34.csv`;
        const longName = `${'a'.repeat(240)}-ab12cd34.${'z'.repeat(16)}`;
        const longKey = `org/ckan/resources/${RESOURCE_ID}/${longName}`;
        expect(resourceObjectKey(hyphenated, RESOURCE_ID)).toBe(hyphenated);
        expect(resourceObjectKey(longKey, RESOURCE_ID)).toBe(longKey);
    });

    it('refuses another resource key, the export cache, and path escapes', () => {
        const other = '6ba7b810-9dad-11d1-80b4-00c04fd430c8';
        expect(
            resourceObjectKey(`org/ckan/resources/${other}/secret.csv`, RESOURCE_ID)
        ).toBeNull();
        expect(
            resourceObjectKey(`_downloads_cache/${RESOURCE_ID}-2020-01-01.csv`, RESOURCE_ID)
        ).toBeNull();
        expect(resourceObjectKey('../secrets', RESOURCE_ID)).toBeNull();
        expect(resourceObjectKey('/etc/passwd', RESOURCE_ID)).toBeNull();
        expect(resourceObjectKey('ckan/resources/a/../../secret', RESOURCE_ID)).toBeNull();
    });
});

describe('contentDisposition', () => {
    it('quotes a download filename', () => {
        expect(contentDisposition('Forest cover.csv')).toBe(
            'attachment; filename="Forest cover.csv"'
        );
    });

    it('strips header and path characters', () => {
        const header = contentDisposition('a.csv"\r\nLocation: https://evil');
        expect(header).toBe(
            'attachment; filename="a.csv___Location_ https___evil"'
        );
    });
});
