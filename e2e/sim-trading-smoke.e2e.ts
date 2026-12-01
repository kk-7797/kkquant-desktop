import { expect, test, type Page } from '@playwright/test'

/**
 * 核心交易链路浏览器冒烟。
 *
 * 覆盖：在线登录 → 工作台落地 → 模拟实例列表 → 暂停 → 启动。
 * 网关、菜单权限与模拟交易接口全部用 route 模拟，避免依赖本地后端；
 * 页面本身、路由守卫、请求链路、状态刷新都走真实前端代码。
 */
test.describe('模拟交易实例冒烟', () => {
  test.beforeEach(async ({ page }) => {
    // 跳过首次启动的模式选择页，直接以“已选在线模式”进入；token 仍由真实登录流程写入。
    // 同时预置风险声明已确认记录，避免首启声明弹窗挡住业务操作。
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

  test('登录后进入工作台，并能暂停/启动模拟实例', async ({ page }) => {
    await mockBackend(page)

    await page.goto('/login', { waitUntil: 'domcontentloaded' })
    await page.getByPlaceholder('用户名').fill('e2e')
    await page.getByPlaceholder('密码').fill('e2e-pass')
    await page.getByRole('button', { name: '登录', exact: true }).click()
    await page.waitForURL('**/workbench')
    await expect(page).toHaveURL(/\/workbench$/)

    await page.goto('/quant/sim-trading/instance', { waitUntil: 'domcontentloaded' })
    await expect(page.getByText('模拟交易实例', { exact: true }).first()).toBeVisible()

    const row = page.getByRole('row', { name: /sim-e2e-001/ })
    await expect(row).toBeVisible()
    await expect(row.getByText('RUNNING')).toBeVisible()

    await row.getByRole('button', { name: '暂停' }).click()
    await expect(row.getByText('PAUSED')).toBeVisible()

    await row.getByRole('button', { name: '启动' }).click()
    await expect(row.getByText('RUNNING')).toBeVisible()
  })
})

async function mockBackend(page: Page): Promise<void> {
  // 兜底：工作台等页面可能顺手拉其他接口，统一返回空数据，避免打到真实网关。
  await page.route('**/api/desktop/**', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, data: [] }) })
  )
  await page.route('**/quant/**', (route) => {
    // 页面路由与接口共用 /quant 前缀：文档导航必须交给 preview 的 SPA fallback。
    if (route.request().resourceType() === 'document') return route.fallback()
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 200, data: null }),
    })
  })

  await page.route('**/api/desktop/auth/captcha/config', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 200, data: { enabled: false } }),
    })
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

  let status = 'RUNNING'
  const instance = () => ({
    id: 1,
    instanceId: 'sim-e2e-001',
    strategyId: 7,
    initialCapital: 1000000,
    status,
    startedAt: '2026-12-01 09:30:00',
    channel: 'SIM',
  })

  await page.route(/\/quant\/sim-trading\/instance(\?.*)?$/, async (route) => {
    if (route.request().resourceType() === 'document') {
      await route.fallback()
      return
    }
    if (route.request().method() !== 'GET') {
      await route.fallback()
      return
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 200, data: { records: [instance()], total: 1 } }),
    })
  })
  await page.route(/\/quant\/sim-trading\/instance\/sim-e2e-001\/(start|pause)$/, async (route) => {
    const action = route.request().url().split('/').pop()
    status = action === 'pause' ? 'PAUSED' : 'RUNNING'
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 200, data: null }),
    })
  })
}
