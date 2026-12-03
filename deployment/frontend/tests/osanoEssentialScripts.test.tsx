import React from 'react';
// eslint-disable-next-line @next/next/no-document-import-in-page
import { Head, NextScript } from 'next/document';
import { describe, expect, it } from 'vitest';
import { markNextScriptsEssential, patchDocumentScripts } from '../src/utils/osanoEssentialScripts';

describe('markNextScriptsEssential', () => {
    it('classifies Next.js runtime scripts as essential and leaves other scripts alone', () => {
        const marked = markNextScriptsEssential([
            React.createElement('script', {
                src: '/_next/static/chunks/webpack-abc.js',
                defer: true,
            }),
            React.createElement('script', {
                src: 'https://cdn.example.com/_next/static/chunks/main.js',
            }),
            React.createElement('script', {
                src: 'https://www.googletagmanager.com/gtm.js',
            }),
            React.createElement('script', {
                id: '__NEXT_DATA__',
                type: 'application/json',
            }),
            null,
        ]);

        const scripts = React.Children.toArray(marked).filter(
            React.isValidElement<Record<string, unknown>>
        );
        expect(scripts).toHaveLength(4);
        expect(scripts[0]?.props['data-osano']).toBe('ESSENTIAL');
        expect(scripts[0]?.props.defer).toBe(true);
        expect(scripts[1]?.props['data-osano']).toBe('ESSENTIAL');
        expect(scripts[2]?.props['data-osano']).toBeUndefined();
        expect(scripts[3]?.props['data-osano']).toBeUndefined();
    });
});

describe('patchDocumentScripts', () => {
    it('finds the script methods on the installed next/document components', () => {
        patchDocumentScripts([Head, NextScript]);

        for (const component of [Head, NextScript]) {
            const prototype = component.prototype as unknown as Record<
                string,
                { __osanoPatched?: boolean } | undefined
            >;
            for (const method of ['getScripts', 'getDynamicChunks', 'getPolyfillScripts']) {
                expect(prototype[method]?.__osanoPatched, `${component.name}.${method}`).toBe(true);
            }
        }
    });
});
