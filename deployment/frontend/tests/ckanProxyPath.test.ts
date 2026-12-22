import { describe, expect, it } from 'vitest';
import { resolveCkanProxyPath } from '../src/server/ckan/proxyPath';

describe('resolveCkanProxyPath', () => {
    it('allows CKAN Action API paths', () => {
        expect(
            resolveCkanProxyPath(['api', '3', 'action', 'datastore_info'])
        ).toBe('/api/3/action/datastore_info');
        expect(
            resolveCkanProxyPath(['api', 'action', 'datastore_search_sql'])
        ).toBe('/api/action/datastore_search_sql');
    });

    it('rejects paths outside the CKAN Action API', () => {
        expect(resolveCkanProxyPath(['api', '3', 'action'])).toBeNull();
        expect(resolveCkanProxyPath(['user', 'login'])).toBeNull();
        expect(
            resolveCkanProxyPath(['api', '3', 'action', '..', 'secret'])
        ).toBeNull();
    });
});
