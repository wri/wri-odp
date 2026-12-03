import React from 'react';

const NEXT_SCRIPT_SRC = '/_next/';
const SCRIPT_METHODS = ['getScripts', 'getDynamicChunks', 'getPolyfillScripts'] as const;

type ScriptMethod = (this: unknown, ...args: unknown[]) => React.ReactNode;

/**
 * Osano Strict mode blocks every script it has not classified. Next.js chunk
 * URLs change on each build, so a platform rule never covers the new files and
 * the page is served as inert HTML. Osano reads `data-osano` only from the
 * original markup (setting it later throws), and ESSENTIAL scripts always run.
 */
export function markNextScriptsEssential(nodes: React.ReactNode): React.ReactNode {
    return React.Children.map(nodes, (child) => {
        if (!React.isValidElement<{ src?: unknown }>(child)) return child;
        const { src } = child.props;
        if (child.type !== 'script' || typeof src !== 'string' || !src.includes(NEXT_SCRIPT_SRC)) {
            return child;
        }
        return React.cloneElement(child, {
            'data-osano': 'ESSENTIAL',
        } as React.HTMLAttributes<HTMLScriptElement>);
    });
}

export function patchDocumentScripts(
    components: Array<{ prototype: Record<string, unknown> }>
) {
    for (const component of components) {
        for (const method of SCRIPT_METHODS) {
            const original = component.prototype[method];
            if (typeof original !== 'function') continue;
            if ((original as { __osanoPatched?: boolean }).__osanoPatched) continue;

            const patched: ScriptMethod & { __osanoPatched?: boolean } = function (
                this: unknown,
                ...args: unknown[]
            ) {
                return markNextScriptsEssential(
                    (original as ScriptMethod).apply(this, args)
                );
            };
            patched.__osanoPatched = true;
            component.prototype[method] = patched;
        }
    }
}
