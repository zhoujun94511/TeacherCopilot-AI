/**
 * Safe pure-TypeScript Markdown-to-HTML renderer for AI replies.
 * Escapes all raw HTML first to prevent XSS before applying Markdown formatting.
 */

function escapeHtml(raw: string): string {
  return raw
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function renderInline(escaped: string): string {
  const inlineCodes: string[] = []
  let text = escaped.replace(/`([^`\n]+)`/g, (_m, code: string) => {
    const idx = inlineCodes.length
    inlineCodes.push(`<code class="md-inline-code">${code}</code>`)
    return `\u0000IC${idx}\u0000`
  })

  text = text
    .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
    .replace(/__([^_\n]+)__/g, '<strong>$1</strong>')
    .replace(/\*([^*\n]+)\*/g, '<em>$1</em>')
    .replace(/~~([^~\n]+)~~/g, '<del>$1</del>')

  return text.replace(/\u0000IC(\d+)\u0000/g, (_m, i: string) => inlineCodes[Number(i)] || '')
}

function isTableSeparator(line: string): boolean {
  const trimmed = line.trim()
  if (!trimmed.includes('|') || !trimmed.includes('-')) return false
  const stripped = trimmed.replace(/^\|/, '').replace(/\|$/, '')
  return stripped
    .split('|')
    .every((cell) => /^:?-{3,}:?$/.test(cell.trim()))
}

function parseTableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => renderInline(cell.trim()))
}

export function renderSafeMarkdown(source: string | null | undefined): string {
  if (!source) return ''
  const normalized = source.replace(/\r\n?/g, '\n')
  const codeBlocks: string[] = []

  // 1. Extract fenced code blocks first (and HTML-escape their contents)
  const withCodePlaceholders = normalized.replace(
    /```([a-zA-Z0-9_-]*)\n?([\s\S]*?)```/g,
    (_m, _lang: string, body: string) => {
      const idx = codeBlocks.length
      codeBlocks.push(`<pre class="md-pre"><code>${escapeHtml(body.replace(/\n$/, ''))}</code></pre>`)
      return `\n\u0000CB${idx}\u0000\n`
    }
  )

  // 2. Escape remaining raw HTML before block/inline parsing
  const lines = escapeHtml(withCodePlaceholders).split('\n')
  const html: string[] = []
  let i = 0

  while (i < lines.length) {
    const line = lines[i]
    const trimmed = line.trim()

    if (!trimmed) {
      i += 1
      continue
    }

    const cbMatch = trimmed.match(/^\u0000CB(\d+)\u0000$/)
    if (cbMatch) {
      html.push(codeBlocks[Number(cbMatch[1])] || '')
      i += 1
      continue
    }

    // Horizontal rule
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      html.push('<hr class="md-hr" />')
      i += 1
      continue
    }

    // Heading (# .. ####)
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/)
    if (headingMatch) {
      const level = headingMatch[1].length
      html.push(`<h${level} class="md-h md-h${level}">${renderInline(headingMatch[2])}</h${level}>`)
      i += 1
      continue
    }

    // Table
    if (trimmed.includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
      const headers = parseTableRow(line)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && lines[i].trim().includes('|') && !lines[i].trim().startsWith('\u0000CB')) {
        rows.push(parseTableRow(lines[i]))
        i += 1
      }
      const thead = `<thead><tr>${headers.map((h) => `<th>${h}</th>`).join('')}</tr></thead>`
      const tbody = rows.length
        ? `<tbody>${rows
            .map((r) => `<tr>${headers.map((_h, colIdx) => `<td>${r[colIdx] ?? ''}</td>`).join('')}</tr>`)
            .join('')}</tbody>`
        : ''
      html.push(`<div class="md-table-wrap"><table class="md-table">${thead}${tbody}</table></div>`)
      continue
    }

    // Blockquote (escaped '>' becomes '&gt;')
    if (trimmed.startsWith('&gt;')) {
      const quoteLines: string[] = []
      while (i < lines.length && lines[i].trim().startsWith('&gt;')) {
        quoteLines.push(renderInline(lines[i].trim().replace(/^&gt;\s?/, '')))
        i += 1
      }
      html.push(`<blockquote class="md-quote">${quoteLines.join('<br />')}</blockquote>`)
      continue
    }

    // Unordered list
    if (/^[-*•]\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
        items.push(`<li>${renderInline(lines[i].trim().replace(/^[-*•]\s+/, ''))}</li>`)
        i += 1
      }
      html.push(`<ul class="md-list">${items.join('')}</ul>`)
      continue
    }

    // Ordered list
    if (/^\d+[.)]\s+/.test(trimmed)) {
      const items: string[] = []
      while (i < lines.length && /^\d+[.)]\s+/.test(lines[i].trim())) {
        items.push(`<li>${renderInline(lines[i].trim().replace(/^\d+[.)]\s+/, ''))}</li>`)
        i += 1
      }
      html.push(`<ol class="md-list">${items.join('')}</ol>`)
      continue
    }

    // Regular paragraph (group contiguous plain lines)
    const paraLines: string[] = []
    while (i < lines.length) {
      const cur = lines[i].trim()
      if (
        !cur ||
        /^\u0000CB\d+\u0000$/.test(cur) ||
        /^#{1,4}\s+/.test(cur) ||
        /^[-*•]\s+/.test(cur) ||
        /^\d+[.)]\s+/.test(cur) ||
        cur.startsWith('&gt;') ||
        /^(-{3,}|\*{3,}|_{3,})$/.test(cur) ||
        (cur.includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1]))
      ) {
        break
      }
      paraLines.push(renderInline(cur))
      i += 1
    }
    html.push(`<p class="md-p">${paraLines.join('<br />')}</p>`)
  }

  return html.join('')
}
