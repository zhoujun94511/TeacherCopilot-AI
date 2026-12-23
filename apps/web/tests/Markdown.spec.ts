import { describe, expect, it } from 'vitest'
import { renderSafeMarkdown } from '@/utils/markdown'

describe('renderSafeMarkdown', () => {
  it('escapes raw HTML tags to prevent XSS', () => {
    const out = renderSafeMarkdown('<script>alert(1)</script><img src=x onerror="alert(2)" />')
    expect(out).not.toContain('<script>')
    expect(out).not.toContain('<img')
    expect(out).toContain('&lt;script&gt;')
    expect(out).toContain('&lt;img')
  })

  it('renders headings, emphasis, lists, code blocks, and tables', () => {
    const md = [
      '# Lesson Plan',
      '',
      'Use **bold**, *italic*, and `inline_code`.',
      '',
      '- Item 1',
      '- Item 2',
      '',
      '1. Step A',
      '2. Step B',
      '',
      '| Name | Score |',
      '| --- | --- |',
      '| Alice | 95 |',
      '',
      '```ts',
      'const x = 1 < 2',
      '```'
    ].join('\n')

    const html = renderSafeMarkdown(md)
    expect(html).toContain('<h1 class="md-h md-h1">Lesson Plan</h1>')
    expect(html).toContain('<strong>bold</strong>')
    expect(html).toContain('<em>italic</em>')
    expect(html).toContain('<code class="md-inline-code">inline_code</code>')
    expect(html).toContain('<ul class="md-list"><li>Item 1</li><li>Item 2</li></ul>')
    expect(html).toContain('<ol class="md-list"><li>Step A</li><li>Step B</li></ol>')
    expect(html).toContain('<table class="md-table">')
    expect(html).toContain('<td>Alice</td><td>95</td>')
    expect(html).toContain('<pre class="md-pre"><code>const x = 1 &lt; 2</code></pre>')
  })
})
