/**
 * B4：承载表单的 Dialog / Drawer 必须是不透明表面，
 * 否则下层标题/表头会透过玻璃底形成"幽灵文字"。
 * 这里用源码级断言锁住 3 个主题令牌 + 2 个选择器，防止只改一处漏两处。
 */
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const root = resolve(__dirname, '../..')
const indexScss = readFileSync(resolve(root, 'src/styles/index.scss'), 'utf-8')
const tokensScss = readFileSync(resolve(root, 'src/styles/tokens.scss'), 'utf-8')

describe('弹窗不透明表面（B4）', () => {
  it('Dialog 与 Drawer 都用 solid 令牌，且不再叠加模糊', () => {
    for (const selector of ['.el-dialog', '.el-drawer']) {
      const start = indexScss.indexOf(`${selector} {`)
      expect(start, `缺少 ${selector} 规则`).toBeGreaterThan(-1)
      const block = indexScss.slice(start, indexScss.indexOf('}', start))
      expect(block).toContain('var(--kk-bg-overlay-solid)')
      expect(block).not.toContain('var(--kk-bg-glass-strong)')
      expect(block).toContain('backdrop-filter: none')
    }
  })

  it('三套主题都定义了 solid 令牌', () => {
    const solidDecls = tokensScss.match(/--kk-bg-overlay-solid:/g) ?? []
    // 默认/深色、ink、light，再加 @supports not (backdrop-filter) 的降级
    expect(solidDecls.length).toBeGreaterThanOrEqual(4)
  })

  it('下拉浮层仍保留毛玻璃（L1 不误伤）', () => {
    expect(indexScss).toContain('.el-popper:not(.is-dark):not(.is-pure)')
    expect(indexScss).toContain('var(--kk-bg-glass-strong)')
  })
})
