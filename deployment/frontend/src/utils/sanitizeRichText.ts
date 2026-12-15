import sanitizeHtml from 'sanitize-html';

/**
 * Allowlist for dataset rich text (the notes editor and CMS HTML).
 * Call this on the string passed to dangerouslySetInnerHTML. Stored notes
 * are attacker-controlled, so formatting tags are kept and everything else
 * — scripts, event handlers, and non-http(s) URLs — is dropped.
 */
const RICH_TEXT_OPTIONS: sanitizeHtml.IOptions = {
    allowedTags: [
        'a',
        'b',
        'blockquote',
        'br',
        'caption',
        'code',
        'col',
        'colgroup',
        'div',
        'em',
        'h1',
        'h2',
        'h3',
        'h4',
        'h5',
        'h6',
        'hr',
        'i',
        'li',
        'ol',
        'p',
        'pre',
        's',
        'span',
        'strong',
        'sub',
        'sup',
        'table',
        'tbody',
        'td',
        'tfoot',
        'th',
        'thead',
        'tr',
        'u',
        'ul',
        'img',
    ],
    allowedAttributes: {
        a: ['href', 'name', 'target', 'rel'],
        code: ['class'],
        pre: ['class'],
        span: ['class'],
        li: ['class'],
        td: ['colspan', 'rowspan'],
        th: ['colspan', 'rowspan', 'scope'],
        img: ['src', 'alt', 'title', 'width', 'height'],
    },
    allowedClasses: {
        code: ['language-*', 'hljs', 'hljs-*'],
        pre: ['language-*'],
        span: ['hljs-*'],
        li: ['list-disc', 'list-decimal'],
    },
    allowedSchemes: ['http', 'https', 'mailto'],
    allowedSchemesByTag: {
        a: ['http', 'https', 'mailto'],
        img: ['http', 'https'],
    },
    allowProtocolRelative: false,
    // Drop the contents of tags whose children the HTML parser would not treat as HTML.
    // svg and math are included so foreign-content markup cannot smuggle tags through.
    nonTextTags: [
        'script',
        'style',
        'textarea',
        'option',
        'xmp',
        'iframe',
        'noembed',
        'noframes',
        'noscript',
        'title',
        'svg',
        'math',
        'plaintext',
    ],
    disallowedTagsMode: 'discard',
    enforceHtmlBoundary: false,
    nestingLimit: 50,
    transformTags: {
        a: (tagName, attribs) => {
            if (attribs.target && attribs.target.toLowerCase() !== '_blank') {
                delete attribs.target;
            }
            if (attribs.href || attribs.target) {
                attribs.rel = 'noopener noreferrer';
            }
            return { tagName, attribs };
        },
    },
};

export function sanitizeRichText(value: string | null | undefined): string {
    if (!value) {
        return '';
    }

    return sanitizeHtml(value, RICH_TEXT_OPTIONS).trim();
}
