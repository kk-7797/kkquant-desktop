import DOMPurify from 'dompurify'

const ALLOWED_TAGS = [
  'b', 'i', 'u', 'a', 'p', 'ul', 'ol', 'li', 'br',
  'strong', 'em', 'h1', 'h2', 'h3',
  'table', 'tr', 'td', 'th', 'img',
]

const ALLOWED_ATTR = ['href', 'src', 'alt', 'title', 'style', 'class']

export function sanitizeRichText(html: string): string {
  if (!html || typeof html !== 'string') return ''
  try {
    return DOMPurify.sanitize(html, {
      ALLOWED_TAGS,
      ALLOWED_ATTR,
      ALLOW_DATA_ATTR: false,
    }) as string
  } catch (e) {
    console.warn('[sanitizeRichText] DOMPurify 不可用，降级为纯文本', e)
    return stripHtml(html)
  }
}

export function sanitizeHtml(html: string): string {
  return sanitizeRichText(html)
}

export function sanitizeText(text: string): string {
  if (!text || typeof text !== 'string') return ''
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#x27;')
}

export function stripHtml(html: string): string {
  if (!html || typeof html !== 'string') return ''
  return html.replace(/<[^>]*>/g, '')
}

export default { sanitizeHtml, sanitizeRichText, sanitizeText, stripHtml }
