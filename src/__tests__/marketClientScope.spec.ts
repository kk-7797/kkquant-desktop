/**
 * 能力边界守卫：客户端只能订阅，不能上架。
 *
 * 产品裁决（2026-11-28）：策略与模型的上架、定价、审核都只发生在网页管理台（kk-vue），
 * 桌面端只保留「订阅」这一侧的浏览与领取。这条边界靠三件事守住：
 *  1. 市场 API 模块不暴露创建/修改/下架条目的接口；
 *  2. 市场页面不出现任何「上架 / 发布到市场」的动作按钮；
 *  3. 页面把边界写成可见文案，引导作者去管理台。
 * 任何一条被破，这份测试先红。
 */
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const API_FILE = join(process.cwd(), 'src/api/modules/strategy-market.ts')
const VIEW_FILE = join(process.cwd(), 'src/views/quant/strategy-market/index.vue')

const apiText = readFileSync(API_FILE, 'utf8')
const viewText = readFileSync(VIEW_FILE, 'utf8')

describe('策略市场：客户端只订阅，不上架', () => {
  it('市场 API 没有创建 / 修改 / 下架条目的写接口', () => {
    // 只允许「领取/购买」这一条写入口，且必须带 /purchase 后缀
    const writes = [...apiText.matchAll(/request\.(post|put|delete)\(\s*[`'"]([^`'"]*)[`'"]/g)]
    expect(writes.length).toBeGreaterThan(0)
    for (const [, method, url] of writes) {
      expect(method).toBe('post')
      expect(url).toContain('/purchase')
    }
  })

  it('市场页面没有「上架 / 发布到市场 / 下架」这类动作文案', () => {
    expect(viewText).not.toMatch(/发布到市场|立即上架|提交上架|下架策略|我的上架|上架表单/)
  })

  it('页面把边界写成可见文案（指向网页管理台）', () => {
    expect(viewText).toContain('MARKET_CLIENT_SCOPE_HINT')
    expect(viewText).toContain('网页管理台')
  })

  it('脚本里只有领取动作，且动作前先过能力判定', () => {
    expect(viewText).toContain("marketListingAction(detail) === 'claim' && !acquired")
    expect(viewText).toContain("marketListingAction(detail.value) !== 'claim'")
  })
})
