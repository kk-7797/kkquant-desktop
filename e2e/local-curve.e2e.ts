import { expect, test } from '@playwright/test'
import { loginAs } from './support/session'

/**
 * 本机账本净值曲线：只有很小的浮盈浮亏时也要看得出斜率，
 * 不能被固定 0.4% 的纵轴留白压成一条直线。
 */
test.describe('本机账本净值曲线', () => {
  test('微小波动也能画出可见斜率', async ({ page }) => {
    await loginAs(page, { spaceType: 'PERSONAL', tradingMode: 'SIM' })

    await page.route('**/api/local-pulse/equity-curve*', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          hasData: true,
          source: 'sim',
          baseCapital: 1_000_000,
          tradeCount: 1,
          startDate: '2026-12-03',
          endDate: '2026-12-04',
          points: [
            { date: '2026-12-03', nav: 1.0 },
            { date: '2026-12-04', nav: 1.0004 },
            { date: '2026-12-04', nav: 1.0001 },
          ],
          metrics: { cumReturn: 0.01, maxDrawdown: 0.03, pointCount: 3 },
          note: '本机模拟账本：历史按成交日成本法，最新点按持仓现价估值（60 秒刷新）',
        }),
      })
    )

    await page.goto('/workbench', { waitUntil: 'domcontentloaded' })
    const line = page.locator('.lp-chart polyline')
    await expect(line).toBeVisible()

    const height = await line.evaluate((el) => (el as SVGPolylineElement).getBBox().height)
    expect(height).toBeGreaterThan(5)
    await expect(page.locator('.lp-sub').first()).toContainText('含最新持仓估值')
  })
})
