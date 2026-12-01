import { expect, test } from '@playwright/test'
import { loginAs } from './support/session'

/**
 * 信号台账 → 成交审计链路。
 *
 * 浏览器端不跑 Python 引擎，信号/成交由本机 API 提供；这里 mock `/api/signals`
 * 的两种真实状态：converted（信号转待确认建议）与 executed（实盘实例成交审计）。
 * 页面、模式过滤（is_paper）、状态文案与只读约束都走真实代码。
 */
test.describe('策略信号台账', () => {
  test('模拟信号转成待确认建议，能看到 advice 关联', async ({ page }) => {
    await loginAs(page, { spaceType: 'PERSONAL', tradingMode: 'SIM' })

    let query = ''
    await page.route('**/api/signals*', (route) => {
      query = new URL(route.request().url()).search
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          count: 1,
          items: [
            {
              id: 'sig-sim-1',
              strategy_id: '7',
              advice_id: 'adv-001',
              symbol: '600519',
              market: 'SH',
              side: 'buy',
              qty: 100,
              price_ref: 1680.5,
              stop_loss: 1600,
              reason: '5/20 均线金叉',
              conflict_status: 'converted',
              conflict_with: null,
              is_paper: true,
              created_at: '2026-12-01 09:31:00',
            },
          ],
        }),
      })
    })

    await page.goto('/agent/trading-hub?tab=signals', { waitUntil: 'domcontentloaded' })
    await expect(page.getByRole('heading', { name: '策略信号台账' })).toBeVisible()
    await expect(page.getByText('模拟盘 · 可裁决')).toBeVisible()

    const row = page.getByRole('row', { name: /600519/ })
    await expect(row).toContainText('已转建议')
    await expect(row).toContainText('adv-001')
    expect(query).toContain('is_paper=true')
  })

  test('实盘成交信号只读展示，按 is_paper=false 查询', async ({ page }) => {
    await loginAs(page, { spaceType: 'PERSONAL', tradingMode: 'LIVE' })

    let query = ''
    await page.route('**/api/signals*', (route) => {
      query = new URL(route.request().url()).search
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          count: 1,
          items: [
            {
              id: 'sig-live-1',
              strategy_id: '9',
              advice_id: null,
              symbol: '000001',
              market: 'SZ',
              side: 'sell',
              qty: 200,
              price_ref: 11.28,
              stop_loss: null,
              reason: '实盘实例 auto_executed',
              conflict_status: 'executed',
              conflict_with: null,
              is_paper: false,
              created_at: '2026-12-01 10:02:00',
            },
          ],
        }),
      })
    })

    await page.goto('/agent/trading-hub?tab=signals', { waitUntil: 'domcontentloaded' })
    await expect(page.getByText('实盘 · 只读审计')).toBeVisible()

    const row = page.getByRole('row', { name: /000001/ })
    await expect(row).toContainText('已成交')
    await expect(row).toContainText('—')
    await expect(row.getByRole('button', { name: '接受' })).toHaveCount(0)
    await expect(row.getByRole('button', { name: '拒绝' })).toHaveCount(0)
    expect(query).toContain('is_paper=false')
  })
})
