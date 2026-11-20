import { marked } from 'marked'
import hljs from 'highlight.js'
import DOMPurify from 'dompurify'

marked.setOptions({
  breaks: true,
  gfm: true,
})

const renderer = new marked.Renderer()
renderer.code = function ({ text, lang }: { text: string; lang?: string }) {
  const language = lang && hljs.getLanguage(lang) ? lang : 'plaintext'
  try {
    const highlighted = hljs.highlight(text, { language }).value
    return `<div class="md-code-block"><code>${highlighted}</code></div>`
  } catch {
    return `<div class="md-code-block"><code>${text}</code></div>`
  }
}
marked.use({ renderer })

export function useMarkdown() {
  function renderMarkdown(content: string): string {
    if (!content) return ''
    const raw = marked.parse(content, { async: false }) as string
    return DOMPurify.sanitize(raw, {
      ADD_ATTR: ['target'],
      FORBID_TAGS: ['style', 'iframe'],
    })
  }

  return { renderMarkdown }
}