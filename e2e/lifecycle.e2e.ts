import { expect, test, type Page } from '@playwright/test'

/**
 * 策略全生命周期闭环的浏览器冒烟（S1/S3/S7 的最小可回归子集）。
 *
 * 接口全部由 page.route 模拟：单机模式在本机回环上跑，断言「一条外网请求都没有」；
 * 页面、路由守卫、占位语、门槛卡渲染都走真实前端代码。
 *
 * 说明：S4（实盘启动）依赖在线登录 + 通道探测 + nonce/PIN，浏览器端无法稳定复现，
 * 由 `tests/acceptance-checklist.md` 的手工项覆盖。
 */
const LOOPBACK = /(127\.0\.0\.1|localhost)/

test.describe('策略全生命周期', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      // 单机模式：不绑账号、零出网
      localStorage.setItem('kk_session_mode', 'STANDALONE')
      localStorage.setItem('kk-desktop-onboarding-done', '1')
      localStorage.setItem('kk-onboarding-done', '1')
      localStorage.setItem(
        'kk_disclaimer_accept_v2',
        JSON.stringify({ at: '2026-12-01T00:00:00.000Z', version: 'v2', env: 'web-e2e' })
      )
    })
  })

  test('S1/S7：单机链路页渲染五步，且只发回环请求', async ({ page }) => {
    const external: string[] = []
    await mockLocalBackend(page, external)

    await page.goto('/standalone/core-flow', { waitUntil: 'domcontentloaded' })

    await expect(page.locator('.step-card')).toHaveCount(5)
    await expect(page.locator('.fp-num')).toContainText('/ 5')
    // 下一步条只在有未完成步骤时出现；已完成/未完成都要能说清原因
    await expect(page.locator('.next-step-bar')).toBeVisible()

    expect(external, `不应发起外网请求：${external.join(', ')}`).toEqual([])
  })

  test('S3：模拟盘显示转实盘门槛与未达标原因', async ({ page }) => {
    await mockLocalBackend(page)

    await page.goto('/agent/paper', { waitUntil: 'domcontentloaded' })

    // 标题与门槛卡片都会出现「转实盘门槛」，按文案断言只需命中最外层那一处
    await expect(page.getByText('转实盘门槛').first()).toBeVisible()
    await expect(page.getByText('还不行').first()).toBeVisible()
    // 未达标时不给「申请转实盘」按钮，避免点了才被拒
    await expect(page.getByRole('button', { name: '申请转实盘' })).toHaveCount(0)
  })
})

async function mockLocalBackend(page: Page, external?: string[]): Promise<void> {
  await page.route('**/*', (route) => {
    const request = route.request()
    const url = request.url()
    const type = request.resourceType()

    // 静态资源与页面文档交给 preview 的 SPA fallback，只有 XHR/fetch 才模拟接口
    if (type !== 'xhr' && type !== 'fetch') return route.fallback()

    if (!LOOPBACK.test(url)) {
      external?.push(url)
      return route.abort()
    }

    const path = new URL(url).pathname
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify(localPayload(path))
    })
  })
}

function localPayload(path: string): Record<string, unknown> {
  if (path.includes('/api/health')) {
    return { ok: true, market: { online: true }, trader: { online: false, sessions: [] } }
  }
  if (path.includes('/api/paper-trading/can-go-live')) {
    return {
      can_go_live: false,
      trading_days: 3,
      min_days: 20,
      paper_win_rate: null,
      blockers: ['模拟运行 3 天，需 ≥ 20 天']
    }
  }
  if (path.includes('/api/paper-trading/summary')) {
    return {
      initial_cash: 100000,
      cash: 100000,
      positions: {},
      trades: 2,
      trading_days: 3,
      started_at: '2026-11-20T09:30:00'
    }
  }
  if (path.includes('/api/trade-channels')) return { ok: true, channels: [] }
  return { count: 0, items: [] }
}