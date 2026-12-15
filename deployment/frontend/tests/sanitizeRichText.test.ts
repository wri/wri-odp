import { describe, expect, it } from 'vitest';
import { sanitizeRichText } from '@/utils/sanitizeRichText';

describe('sanitizeRichText', () => {
    it('keeps the formatting the notes editor produces', () => {
        const clean = sanitizeRichText(
            [
                '<p>The <strong>forest</strong> dataset covers <em>2020</em>.</p>',
                '<ul><li class="list-disc"><p>Item one</p></li></ul>',
                '<pre><code class="language-python">print("hi")</code></pre>',
                '<p><a href="https://www.wri.org/data" target="_blank">WRI</a></p>',
            ].join('')
        );

        expect(clean).toContain('<p>The <strong>forest</strong> dataset covers <em>2020</em>.</p>');
        expect(clean).toContain('<li class="list-disc">');
        expect(clean).toContain('<code class="language-python">');
        expect(clean).toContain('href="https://www.wri.org/data"');
        expect(clean).toContain('target="_blank"');
        expect(clean).toContain('rel="noopener noreferrer"');
    });

    it('drops protocol-relative links and non-blank targets', () => {
        const clean = sanitizeRichText(
            '<a href="//evil.example/phish" target="_top">click</a>'
        );

        expect(clean).toContain('click');
        expect(clean).not.toContain('evil.example');
        expect(clean).not.toContain('target=');
    });

    it('keeps mailto and same-site links', () => {
        const clean = sanitizeRichText(
            '<p><a href="mailto:data@wri.org">Email</a> <a href="/datasets/trees">Trees</a></p>'
        );

        expect(clean).toContain('href="mailto:data@wri.org"');
        expect(clean).toContain('href="/datasets/trees"');
    });

    it('drops script markup and its contents', () => {
        expect(sanitizeRichText('<p>Visible</p><script>alert(1)</script>')).toBe('<p>Visible</p>');
        expect(sanitizeRichText('<scr<script>ipt>alert(1)</script>')).not.toMatch(/<script/i);
    });

    it('drops event handlers, dangerous URLs, and active content', () => {
        const payloads = [
            '<img src=x onerror=alert(1)>',
            '<img src="javascript:alert(1)">',
            '<a href="javascript:alert(1)">click</a>',
            '<a href="JaVaScRiPt:alert(1)">click</a>',
            '<a href="&#106;avascript:alert(1)">click</a>',
            '<a href="data:text/html,<script>alert(1)</script>">click</a>',
            '<a href="//evil.example/phish">click</a>',
            '<p onclick="alert(1)">text</p>',
            '<iframe src="https://evil.example"></iframe>',
            '<object data="https://evil.example"></object>',
            '<embed src="https://evil.example">',
            '<svg><script>alert(1)</script></svg>',
            '<math><mi>x</mi><mglyph><style><!--</style><img src=x onerror=alert(1)>',
            '<svg><textarea><img src=x onerror=alert(1)></textarea></svg>',
            '<noscript><p title="</noscript><img src=x onerror=alert(1)>">',
            '<form action="javascript:alert(1)"><button>go</button></form>',
        ];

        for (const payload of payloads) {
            const clean = sanitizeRichText(payload);
            expect(clean, payload).not.toMatch(/<\s*script/i);
            expect(clean, payload).not.toMatch(/\son\w+\s*=/i);
            expect(clean, payload).not.toMatch(/javascript\s*:/i);
            expect(clean, payload).not.toMatch(/data\s*:/i);
            expect(clean, payload).not.toMatch(/<\s*(iframe|object|embed|svg|math|form)\b/i);
        }
    });

    it('returns empty for empty input', () => {
        expect(sanitizeRichText(null)).toBe('');
        expect(sanitizeRichText(undefined)).toBe('');
        expect(sanitizeRichText('')).toBe('');
        expect(sanitizeRichText('   ')).toBe('');
    });
});
