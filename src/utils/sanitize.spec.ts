// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { sanitizeRichText, sanitizeText, stripHtml, sanitizeHtml } from './sanitize'

describe('富文本消毒 sanitizeRichText', () => {
  it('剥离 <script> 标签与内联事件属性', () => {
    const dirty = '<p>正常文本</p><script>alert(1)</script><img src="x" onerror="alert(2)">'
    const out = sanitizeRichText(dirty)
    expect(out).not.toContain('<script')
    expect(out).not.toContain('onerror')
    expect(out).toContain('正常文本')
  })

  it('保留白名单内的加粗、链接、段落标签', () => {
    const out = sanitizeRichText('<p><b>加粗</b><a href="https://example.com">链接</a></p>')
    expect(out).toContain('<b>加粗</b>')
    expect(out).toContain('href="https://example.com"')
  })

  it('拦截 javascript: 伪协议链接', () => {
    const out = sanitizeRichText('<a href="javascript:alert(1)">恶意链接</a>')
    expect(out).not.toContain('javascript:')
  })

  it('非字符串入参返回空串', () => {
    expect(sanitizeRichText('')).toBe('')
    // @ts-expect-error 入参类型守卫
    expect(sanitizeRichText(null)).toBe('')
    // @ts-expect-error 入参类型守卫
    expect(sanitizeRichText(undefined)).toBe('')
  })

  it('sanitizeHtml 与 sanitizeRichText 行为一致', () => {
    expect(sanitizeHtml('<b>x</b><script>y</script>')).toBe(sanitizeRichText('<b>x</b><script>y</script>'))
  })
})

describe('纯文本转义 sanitizeText', () => {
  it('转义 & < > " \' 为 HTML 实体', () => {
    expect(sanitizeText('<script>&"\'')).toBe('&lt;script&gt;&amp;&quot;&#x27;')
  })

  it('非字符串返回空串', () => {
    // @ts-expect-error 入参类型守卫
    expect(sanitizeText(null)).toBe('')
  })
})

describe('stripHtml', () => {
  it('移除所有标签只留文本', () => {
    expect(stripHtml('<p>hello <b>world</b></p>')).toBe('hello world')
  })

  it('非字符串返回空串', () => {
    // @ts-expect-error 入参类型守卫
    expect(stripHtml(123)).toBe('')
  })
})
