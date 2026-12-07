import { expect, test, type Page } from '@playwright/test'
import { loginAs } from './support/session'

/**
 * 交易流水（只读审计视图）浏览器用例。
 *
 * 这条页面是审计入口：账户性质三态（实盘 / 模拟 / 未分类）如果被界面「抹平」，
 * 用户就会把模拟成交当真实成交看；「未分类」也不允许默认算实盘。
 * 第二个用例守筛选口径：选了市场就必须把参数发给后端，不选就必须不传，
 * 否则「全部（含未分类）」会被前端悄悄缩成某一类。
 */

const ORDER_ROWS = [
  {
    id: 1,
    orderLogId: 'OL-LIVE',
    symbol: '600000',
    action: 'BUY',
    quantity: 100,
    price: 10,
    status: 'FILLED',
    channel: 'relay',
    accountId: 12,
    accountType: 'LIVE',
    createTime: '2026-12-01 09:31:00',
  },
  {
    id: 2,
    orderLogId: 'OL-SIM',
    symbol: '000001',
    action: 'SELL',
    quantity: 200,
    price: 5,
    status: 'SENT',
    channel: 'sim',
    accountId: 13,
    accountType: 'SIM',
    createTime: '2026-12-01 10:02:00',
  },
  {
    id: 3,
    orderLogId: 'OL-UNK',
    symbol: '300750',
    action: 'BUY',
    quantity: 100,
    price: 180,
    status: 'UNKNOWN',
    channel: 'relay',
    createTime: '2026-12-01 10:30:00',
  },
]

const FILL_ROW = {
  id: 1,
  fillId: 'FILL-LIVE-1',
  orderLogId: 'OL-LIVE',
  symbol: '600000',
  action: 'BUY',
  fillPrice: 10.02,
  fillQuantity: 100,
  commission: 5,
  accountId: 12,
  accountType: 'LIVE',
  fillTime: '2026-12-01 09:31:03',
}

async function mockTradeFlow(
  page: Page,
  hooks: { onOrderQuery?: (url: string) => void; onFillQuery?: (url: string) => void } = {}
): Promise<void> {
  await page.route(/\/quant\/trade-flow\/order\/list/, async (route) => {
    hooks.onOrderQuery?.(route.request().url())
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 200, data: { records: ORDER_ROWS, total: ORDER_ROWS.length } }),
    })
  })
  await page.route(/\/quant\/trade-flow\/fill\/list/, async (route) => {
    hooks.onFillQuery?.(route.request().url())
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 200, data: { records: [FILL_ROW], total: 1 } }),
    })
  })
}

test.describe('交易流水审计视图', () => {
  test('账户性质三态如实呈现，点「成交」按委托号收敛', async ({ page }) => {
    const orderQueries: string[] = []
    const fillQueries: string[] = []
    await loginAs(page, { spaceType: 'ENTERPRISE' })
    await mockTradeFlow(page, {
      onOrderQuery: (url) => orderQueries.push(url),
      onFillQuery: (url) => fillQueries.push(url),
    })

    await page.goto('/quant/trade-flow', { waitUntil: 'domcontentloaded' })
    await expect(page.getByText('交易流水', { exact: true }).first()).toBeVisible()

    const liveRow = page.getByRole('row', { name: /OL-LIVE/ })
    const simRow = page.getByRole('row', { name: /OL-SIM/ })
    const unknownRow = page.getByRole('row', { name: /OL-UNK/ })
    await expect(liveRow).toBeVisible()
    await expect(liveRow).toContainText('实盘')
    await expect(simRow).toContainText('模拟')
    // 未知通道不得默认算实盘：必须显式显示「未分类」
    await expect(unknownRow).toContainText('未分类')
    await expect(unknownRow).not.toContainText('实盘')

    // 委托 → 成交：点该行「成交」按钮，应带上 orderLogId 且页面出现收敛提示
    await liveRow.getByRole('button', { name: '成交' }).click()
    await expect(page.getByText(/已按委托流水号 OL-LIVE 收敛/)).toBeVisible()
    await expect(page.getByRole('row', { name: /FILL-LIVE-1/ })).toBeVisible()
    expect(fillQueries.at(-1) ?? '').toContain('orderLogId=OL-LIVE')

    // 首屏默认加载委托时，不得带任何市场口径
    expect(orderQueries.length).toBeGreaterThan(0)
    expect(orderQueries[0]).not.toContain('market=')
  })

  test('市场口径按选择透传：选实盘发 market=LIVE，重置后不再携带', async ({ page }) => {
    const orderQueries: string[] = []
    await loginAs(page, { spaceType: 'ENTERPRISE' })
    await mockTradeFlow(page, { onOrderQuery: (url) => orderQueries.push(url) })

    await page.goto('/quant/trade-flow', { waitUntil: 'domcontentloaded' })
    await expect(page.getByRole('row', { name: /OL-LIVE/ })).toBeVisible()
    const initialCount = orderQueries.length

    await page.locator('.filter-form .el-select').first().click()
    await page.locator('.el-select-dropdown__item', { hasText: '实盘 LIVE' }).first().click()
    await expect.poll(() => orderQueries.length).toBeGreaterThan(initialCount)
    expect(orderQueries.at(-1) ?? '').toContain('market=LIVE')

    await page.getByRole('button', { name: '重置' }).click()
    await expect.poll(() => orderQueries.at(-1) ?? '').not.toContain('market=')
  })
})
