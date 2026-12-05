import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

/**
 * 2.0.5 真机回归：Tauri v2 会往 `style-src` 里追加 `'nonce-...'`，
 * 而 CSP 规定一旦出现 nonce，同指令里的 `'unsafe-inline'` 就整条失效——
 * ECharts/vue-echarts 初始化时靠 `element.style.width/height` 撑画布，
 * 被拦掉之后 canvas 是 0 尺寸，页面上只剩卡片标题、图一片空白（2.0.2–2.0.4 的真机现象）。
 * 所以 `app.security.dangerousDisableAssetCspModification` 必须列出 style-src；
 * 这条测试防止后续有人"顺手清理配置"又把它删掉。
 */
const conf = JSON.parse(
  readFileSync(resolve(__dirname, '../../../src-tauri/tauri.conf.json'), 'utf8'),
) as {
  app?: { security?: { csp?: string; dangerousDisableAssetCspModification?: unknown } }
}

describe('tauri.conf.json 的 CSP 不能再把内联样式拦掉', () => {
  it('style-src 保留 unsafe-inline', () => {
    expect(conf.app?.security?.csp ?? '').toContain("style-src 'self' 'unsafe-inline'")
  })

  it('style-src 关闭 Tauri 的 nonce 改写（否则 unsafe-inline 失效）', () => {
    const disabled = conf.app?.security?.dangerousDisableAssetCspModification
    const ok = disabled === true
      || (Array.isArray(disabled) && (disabled as string[]).includes('style-src'))
    expect(ok).toBe(true)
  })
})
