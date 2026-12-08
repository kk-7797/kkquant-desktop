import { expect, test, type Page } from '@playwright/test'
import { mockNoise } from './support/session'

/**
 * 交易渠道护栏的浏览器冒烟（审计表 6 第 5 条）。
 *
 * 桌面端没有"手工下单"入口：委托全部来自引擎，界面只负责通道就绪与凭证管理。
 * 因此这里守的是下单之前那两道闸门——
 * 1. 通道未就绪时必须把每条 blocker 原文摊开，且缺账户标识时不允许提交绑定；
 * 2. 凭证级资金/持仓查询失败时必须给出中文原因，不能只弹个空框。
 */
test.describe('交易渠道护栏', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      localStorage.setItem('kk_session_mode', 'ONLINE')
      localStorage.setItem('kk_space_type', 'ENTERPRISE')
      localStorage.setItem('kk-desktop-onboarding-done', '1')
      localStorage.setItem('kk-onboarding-done', '1')
      localStorage.setItem(
        'kk_disclaimer_accept_v2',
        JSON.stringify({ at: '2026-12-01T00:00:00.000Z', version: 'v2', env: 'web-e2e' })
      )
    })
  })

  test('通道未就绪时摊开 blocker，且缺账户标识不允许绑定', async ({ page }) => {
    const created = await mockBrokerBackend(page)

    await page.goto('/login', { waitUntil: 'domcontentloaded' })
    await page.getByPlaceholder('用户名').fill('e2e')
    await page.getByPlaceholder('密码').fill('e2e-pass')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/workbench')

    await page.goto('/quant/broker', { waitUntil: 'domcontentloaded' })
    await expect(page.getByRole('heading', { name: '交易渠道管理' })).toBeVisible()

    // 通道不可用不能只显示"不可用"：quant-desk 的 enablement.blockers 必须原样透传。
    await expect(page.getByText('不可用')).toBeVisible()
    await expect(page.getByText('· 缺少交易令牌')).toBeVisible()
    await expect(page.getByText('· 实盘总开关未开启')).toBeVisible()

    await page.getByRole('button', { name: '绑定券商凭证' }).click()
    const dialog = page.locator('.el-dialog')
    await expect(dialog).toBeVisible()
    await dialog.getByRole('button', { name: '确定绑定' }).click()

    // 表单校验先拦：账户标识为空时不能发创建请求。
    await expect(dialog.getByText('请输入账户标识')).toBeVisible()
    expect(created.count).toBe(0)
  })

  test('凭证资金查询失败时给出中文原因，不显示空白弹窗', async ({ page }) => {
    await mockBrokerBackend(page)

    await page.goto('/login', { waitUntil: 'domcontentloaded' })
    await page.getByPlaceholder('用户名').fill('e2e')
    await page.getByPlaceholder('密码').fill('e2e-pass')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/workbench')

    await page.goto('/quant/broker', { waitUntil: 'domcontentloaded' })

    const row = page.getByRole('row', { name: /acct-1/ })
    await expect(row).toBeVisible()
    await row.getByRole('button', { name: '资金' }).click()

    const detail = page.locator('.el-dialog').filter({ hasText: 'relay · 资金' })
    await expect(detail).toBeVisible()
    await expect(detail).toContainText('查询失败：券商通道未就绪')
  })
})

async function mockBrokerBackend(page: Page): Promise<{ count: number }> {
  // 先用兜底拦掉真实网络：预览服务的 /quant/** 代理会打到真实网关，
  // 未 mock 的接口（client/offline、agent/heartbeat、monitor/equity-curve 等）
  // 会拿到 401，axios 拦截器随即清 token 把人踢回登录页（实测现场）。
  // 顺序要求：兜底先注册，下面的具体 mock 后注册才能覆盖它。
  await mockNoise(page)
  await page.route('**/api/desktop/**', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, data: [] }) })
  )
  await page.route('**/api/desktop/auth/captcha/config', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, data: { enabled: false } }) })
  )
  await page.route('**/api/desktop/auth/login', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        code: 200,
        data: {
          token: 'e2e-token',
          userId: 'e2e-user',
          username: 'e2e',
          nickname: 'E2E',
          tenantId: 'default',
          activeSpace: { spaceType: 'ENTERPRISE' },
        },
      }),
    })
  )
  await page.route('**/api/desktop/system/menu/perms', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, data: [] }) })
  )

  const created = { count: 0 }

  await page.route('**/quant/broker/supported', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, data: ['relay', 'demo'] }) })
  )
  await page.route('**/quant/broker/channels', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        code: 200,
        data: [
          { name: 'relay', available: true },
          { name: 'demo', available: false },
        ],
      }),
    })
  )
  await page.route('**/quant/broker/trade-channels', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        code: 200,
        data: {
          ok: true,
          javaEnabled: true,
          channels: [
            {
              spec: { code: 'guling', name: 'guling 通道' },
              enablement: { ready: false, blockers: ['缺少交易令牌', '实盘总开关未开启'] },
            },
          ],
        },
      }),
    })
  )
  await page.route('**/quant/broker/credentials', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        code: 200,
        data: [
          {
            credentialId: 1,
            brokerName: 'relay',
            accountId: 'acct-1',
            credentialRef: 'ref-1',
            isActive: true,
            createTime: '2026-11-01 10:00',
          },
        ],
      }),
    })
  )
  await page.route('**/quant/broker/credentials/1/balance', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 500, msg: '券商通道未就绪', data: null }),
    })
  )
  await page.route('**/quant/broker/credential', (route) => {
    if (route.request().method() !== 'POST') return route.fallback()
    created.count += 1
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, data: 1 }) })
  })

  return created
}
