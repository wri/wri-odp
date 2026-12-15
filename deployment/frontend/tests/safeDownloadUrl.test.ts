import { describe, expect, it } from 'vitest';
import { safeDownloadUrl } from '@/utils/safeDownloadUrl';

const base = 'https://datasets.wri.org';

describe('safeDownloadUrl', () => {
    it('keeps http(s) downloads and same-origin proxy paths', () => {
        expect(safeDownloadUrl('https://files.example.com/data.csv', base)).toBe(
            'https://files.example.com/data.csv'
        );
        expect(safeDownloadUrl('http://files.example.com/data.csv', base)).toBe(
            'http://files.example.com/data.csv'
        );
        expect(safeDownloadUrl('/api/data-api-download?dataset=trees', base)).toBe(
            'https://datasets.wri.org/api/data-api-download?dataset=trees'
        );
    });

    it('drops scriptable and non-http schemes', () => {
        const blocked = [
            'javascript:alert(1)',
            'JAVASCRIPT:alert(1)',
            'javascript:alert(1)//https://files.example.com',
            'data:text/html,<script>alert(1)</script>',
            'vbscript:msgbox(1)',
            'file:///etc/passwd',
            'blob:https://datasets.wri.org/uuid',
        ];

        for (const url of blocked) {
            expect(safeDownloadUrl(url, base), url).toBeNull();
        }
    });

    it('drops empty and missing values', () => {
        expect(safeDownloadUrl('', base)).toBeNull();
        expect(safeDownloadUrl('   ', base)).toBeNull();
        expect(safeDownloadUrl(undefined, base)).toBeNull();
        expect(safeDownloadUrl(null, base)).toBeNull();
    });
});
