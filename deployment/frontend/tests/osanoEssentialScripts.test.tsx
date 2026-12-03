import React from 'react';
import { describe, expect, it } from 'vitest';
import { markNextScriptsEssential } from '../src/utils/osanoEssentialScripts';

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

        const scripts = React.Children.toArray(marked).filter(React.isValidElement);
        expect(scripts).toHaveLength(4);
        expect(scripts[0]?.props['data-osano']).toBe('ESSENTIAL');
        expect(scripts[0]?.props.defer).toBe(true);
        expect(scripts[1]?.props['data-osano']).toBe('ESSENTIAL');
        expect(scripts[2]?.props['data-osano']).toBeUndefined();
        expect(scripts[3]?.props['data-osano']).toBeUndefined();
    });
});
