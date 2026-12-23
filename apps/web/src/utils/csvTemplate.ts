import { triggerBlobDownload } from '@/utils/fileDownload'

function escapeCsvCell(value: string): string {
  const str = String(value ?? '')
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`
  }
  return str
}

export function downloadCsvTemplate(filename: string, headers: string[], sampleRows: string[][] = []): void {
  const lines = [headers.map(escapeCsvCell).join(',')]
  for (const row of sampleRows) {
    lines.push(row.map(escapeCsvCell).join(','))
  }
  const csvContent = `\uFEFF${lines.join('\r\n')}\r\n`
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8' })
  triggerBlobDownload(blob, filename)
}
