import { describe, expect, it } from 'vitest';
import {
    buildCkanProxyUrl,
    isAllowedCkanProxyAction,
    resolveCkanProxyPath,
} from '../src/server/ckan/proxyPath';

describe('resolveCkanProxyPath', () => {
    it('allows CKAN Action API paths', () => {
        expect(
            resolveCkanProxyPath(['api', '3', 'action', 'datastore_info'])
        ).toBe('/api/3/action/datastore_info');
        expect(
            resolveCkanProxyPath(['api', 'action', 'datastore_search_sql'])
        ).toBe('/api/action/datastore_search_sql');
        expect(
            resolveCkanProxyPath('///api/3/action/package_show///')
        ).toBe('/api/3/action/package_show');
    });

    it('rejects paths outside the CKAN Action API', () => {
        expect(resolveCkanProxyPath(['api', '3', 'action'])).toBeNull();
        expect(resolveCkanProxyPath(['user', 'login'])).toBeNull();
        expect(
            resolveCkanProxyPath(['api', '3', 'action', '..', 'secret'])
        ).toBeNull();
        expect(
            resolveCkanProxyPath(['api', '3', 'action', '%2e%2e', 'secret'])
        ).toBeNull();
        expect(
            resolveCkanProxyPath(['https:', '', 'evil.example', 'api', '3', 'action', 'package_show'])
        ).toBeNull();
        expect(
            resolveCkanProxyPath(['api', '3', 'action', 'package_show', 'extra'])
        ).toBeNull();
    });
});

describe('isAllowedCkanProxyAction', () => {
    it('allows the read actions used by browser callers', () => {
        expect(isAllowedCkanProxyAction('/api/3/action/datastore_info')).toBe(
            true
        );
        expect(
            isAllowedCkanProxyAction('/api/action/datastore_search_sql')
        ).toBe(true);
        expect(
            isAllowedCkanProxyAction('/api/3/action/pending_dataset_show')
        ).toBe(true);
        expect(isAllowedCkanProxyAction('/api/3/action/resource_show')).toBe(
            true
        );
    });

    it('rejects token minting and other unneeded actions', () => {
        expect(isAllowedCkanProxyAction('/api/3/action/api_token_create')).toBe(
            false
        );
        expect(isAllowedCkanProxyAction('/api/3/action/package_show')).toBe(
            false
        );
        expect(isAllowedCkanProxyAction('/api/3/action/user_update')).toBe(
            false
        );
    });
});

describe('buildCkanProxyUrl', () => {
    it('pins the request to the configured CKAN origin', () => {
        const url = buildCkanProxyUrl(
            '/api/3/action/package_show',
            'http://localhost:5000/private-admin'
        );

        expect(url?.origin).toBe('http://localhost:5000');
        expect(url?.pathname).toBe('/private-admin/api/3/action/package_show');
    });

    it('keeps the Compose CKAN mount path', () => {
        const url = buildCkanProxyUrl(
            '/api/3/action/datastore_info',
            'http://ckan-dev:5000/private-admin/en'
        );

        expect(url?.origin).toBe('http://ckan-dev:5000');
        expect(url?.pathname).toBe(
            '/private-admin/en/api/3/action/datastore_info'
        );
    });

    it('builds an origin-only CKAN URL without a mount path', () => {
        const url = buildCkanProxyUrl(
            '/api/3/action/resource_show',
            'http://localhost:5000'
        );

        expect(url?.pathname).toBe('/api/3/action/resource_show');
    });

    it('rejects paths that would leave the CKAN origin', () => {
        expect(
            buildCkanProxyUrl(
                'https://evil.example/api/3/action/package_show',
                'http://localhost:5000'
            )
        ).toBeNull();
        expect(
            buildCkanProxyUrl(
                '//evil.example/api/3/action/package_show',
                'http://localhost:5000'
            )
        ).toBeNull();
    });
});
