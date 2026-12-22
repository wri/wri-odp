import { describe, expect, it } from 'vitest';
import { sysadminFromCkanSession } from '../src/server/ckanSession';

describe('sysadminFromCkanSession', () => {
    it('grants sysadmin only when CKAN currently reports it', () => {
        expect(
            sysadminFromCkanSession({
                state: 'active',
                name: 'admin',
                sysadmin: true,
            })
        ).toBe(true);
    });

    it('drops a stale sysadmin claim after CKAN demotes the account', () => {
        expect(
            sysadminFromCkanSession({
                state: 'active',
                name: 'admin',
                sysadmin: false,
            })
        ).toBe(false);
    });

    it('fails closed when CKAN cannot confirm the privilege', () => {
        expect(sysadminFromCkanSession({ state: 'unreachable' })).toBe(false);
        expect(sysadminFromCkanSession({ state: 'revoked' })).toBe(false);
    });
});
