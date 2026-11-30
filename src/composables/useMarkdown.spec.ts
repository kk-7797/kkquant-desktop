import { describe, expect, it } from 'vitest'
import { useMarkdown } from './useMarkdown'

describe('useMarkdown 渲染与净化', () => {
  it('空内容返回空串', () => {
    const { renderMarkdown } = useMarkdown()
    expect(renderMarkdown('')).toBe('')
  })

  it('标题与段落渲染为 HTML', () => {
    const { renderMarkdown } = useMarkdown()
    const html = renderMarkdown('# 标题\n\n正文内容')
    expect(html).toContain('<h1')
    expect(html).toContain('标题')
    expect(html).toContain('<p>正文内容</p>')
  })

  it('代码块走高亮容器', () => {
    const { renderMarkdown } = useMarkdown()
    const html = renderMarkdown('```js\nconsole.log(1)\n```')
    expect(html).toContain('md-code-block')
    expect(html).toContain('hljs')
    expect(html).toContain('console')
  })

  it('剥离 script 脚本，禁止 iframe/style', () => {
    const { renderMarkdown } = useMarkdown()
    const html = renderMarkdown('<script>alert(1)</script><iframe src="x"></iframe><style>a{}</style>')
    expect(html).not.toContain('<script')
    expect(html).not.toContain('<iframe')
    expect(html).not.toContain('<style')
  })

  it('GFM 换行生效', () => {
    const { renderMarkdown } = useMarkdown()
    const html = renderMarkdown('第一行\n第二行')
    expect(html).toContain('<br')
  })
})
