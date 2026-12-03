import { expect, test, type Locator, type Page } from '@playwright/test'
import { loginAs, seedStandalone } from './support/session'

/**
 * A 股收益色回归：赚红亏绿。
 *
 * 1. AI 助手的本机回测结果：校验「收益 / 年化」两项的最终计算色；
 * 2. 工作台「持仓风险」卡：校验今日盈亏亏损=绿、盈利=红。
 * 两处都用真实浏览器读 getComputedStyle，避免只改 class 名、CSS 仍取反。
 */
test.describe('收益颜色口径', () => {
  test('回测收益为正显示红色，为负显示绿色', async ({ page }) => {
    await loginAs(page, { spaceType: 'ENTERPRISE', tradingMode: 'SIM' })

    let positive = true
    await page.route('**/api/backtest', (route) => {
      const pnl = positive ? 5.6 : -5.6
      const annual = positive ? 12.3 : -12.3
      return route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          strategy: 'MA_CROSS',
          bars: 500,
          initial_cash: 100000,
          final_value: positive ? 105600 : 94400,
          pnl: positive ? 5600 : -5600,
          return_pct: pnl,
          max_drawdown_pct: 8.9,
          annualized_return: annual,
          sharpe_ratio: 1.2,
          calmar_ratio: 1.4,
          trades: { total: 10, won: 6, lost: 4, win_rate: 60 },
        }),
      })
    })

    await page.goto('/ai-assistant', { waitUntil: 'domcontentloaded' })
    await expect(page.getByRole('heading', { name: 'AI 量化助手' })).toBeVisible()

    const run = page.getByRole('button', { name: '运行回测' })
    const ret = page.locator('.aa-metrics b').nth(0)
    const annual = page.locator('.aa-metrics b').nth(4)

    await run.click()
    await expect(ret).toHaveText('5.6%')
    expect(await toneOf(ret)).toBe('red')
    expect(await toneOf(annual)).toBe('red')

    positive = false
    await run.click()
    await expect(ret).toHaveText('-5.6%')
    expect(await toneOf(ret)).toBe('green')
    expect(await toneOf(annual)).toBe('green')
  })

  test('工作台持仓风险：亏损显示绿色，盈利显示红色', async ({ page }) => {
    // 单机模式才渲染经典工作台（在线模式走 OnlineWorkbench，没有这张风险卡）
    await seedStandalone(page, 'SIM')

    let pnl = -460
    // 本机引擎接口（单机模式只打本机，不需要 mockNoise 的泛化桩）
    await mockWorkbenchEngine(page, () => pnl)

    await page.goto('/workbench', { waitUntil: 'domcontentloaded' })
    const value = page.locator('.wb-metric', { hasText: '今日盈亏' }).locator('.wb-metric-value')
    await expect(value).toContainText('-460.00')
    expect(await toneOf(value)).toBe('green')

    pnl = 460
    await page.reload({ waitUntil: 'domcontentloaded' })
    await expect(value).toContainText('+460.00')
    expect(await toneOf(value)).toBe('red')
  })
})

async function toneOf(locator: Locator): Promise<'red' | 'green' | 'neutral'> {
  const color = await locator.evaluate((el) => getComputedStyle(el).color)
  const values = color.match(/\d+(?:\.\d+)?/g)?.map(Number) ?? []
  const [r = 0, g = 0, b = 0] = values
  if (r > g && r > b) return 'red'
  if (g > r && g > b) return 'green'
  return 'neutral'
}

function json(route: Parameters<Parameters<Page['route']>[1]>[0], body: unknown) {
  return route.fulfill({
    status: 200,
    contentType: 'application/json',
    body: JSON.stringify(body),
  })
}

/**
 * 本机引擎的最小可用桩：健康检查必须 `ok:true`，否则 localJson 会先等引擎 40s 再报
 * 「引擎未连接」，页面根本走不到风险卡。
 */
async function mockWorkbenchEngine(page: Page, pnl: () => number) {
  await page.route('**/api/health', (route) =>
    json(route, {
      ok: true,
      market: { online: true, base_url: 'http://127.0.0.1:9000' },
      trader: { online: false, sessions: [] },
    })
  )
  await page.route('**/api/risk/overview', (route) => json(route, riskOverview(pnl())))
  await page.route('**/api/trust', (route) =>
    json(route, {
      current_level: 'L1',
      target_level: 'L2',
      dry_run: true,
      days_elapsed: 1,
      days_needed: 30,
      win_rate: 0,
      win_rate_needed: 55,
      samples: 0,
      samples_needed: 20,
      incidents: 0,
      can_upgrade: false,
      blockers: [],
    })
  )
  await page.route('**/api/alerts**', (route) => json(route, { count: 0, items: [] }))
  await page.route('**/api/advice/stats**', (route) =>
    json(route, {
      period: 'week',
      proposed: 0,
      rejected: 0,
      executed: 0,
      expired: 0,
      settled: 0,
      win_rate: 0,
      avg_pnl_pct: 0,
      accept_rate: 0,
    })
  )
  await page.route('**/api/advice**', (route) => json(route, { count: 0, items: [] }))
  await page.route('**/api/runs**', (route) => json(route, { count: 0, items: [] }))
  await page.route('**/api/strategies**', (route) => json(route, { count: 0, items: [] }))
  await page.route('**/api/paper-trading/summary**', (route) =>
    json(route, {
      initial_cash: 1000000,
      cash: 915110.54,
      positions: { USZA300750: { qty: 400, avg_cost: 212.16, available: 0 } },
      trades: 1,
      trading_days: 0,
      started_at: '2026-12-03T09:08:33',
    })
  )
}

/** /api/risk/overview 的模拟返回：source 必须是 paper，否则工作台按「口径不一致」拒渲染 */
function riskOverview(pnl: number) {
  return {
    as_of: '2026-12-03T15:10:00',
    source: 'paper',
    position_count: 1,
    concentration: {
      max_symbol: 'USZA300750',
      max_weight_pct: 100,
      basis: 'market_value',
      basis_note: '按实时市值占比计算',
      top: [{ symbol: 'USZA300750', weight_pct: 100 }],
    },
    today_pnl: { value: pnl, pct: (pnl / 85000) * 100, covered: 1, total: 1, reason: null },
    daily_quota: {
      dry_run: true,
      cap: null,
      used: 0,
      remaining: null,
      used_pct: null,
      orders: 0,
      note: '未配置日内上限',
    },
    quotes: { online: true, error: null },
    paper_account: {
      cash: 915110.54,
      initial_cash: 1000000,
      position_cost: 84864,
      market_value: 84660,
      total_asset: 999770.54,
      total_pnl: -229.46,
      today_pnl: pnl,
      today_pnl_pct: (pnl / 85000) * 100,
      quote_complete: true,
      position_count: 1,
    },
  }
}
