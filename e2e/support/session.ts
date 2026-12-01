import type { Page } from '@playwright/test'

export type SpaceType = 'PERSONAL' | 'ENTERPRISE'
export type TradingMode = 'SIM' | 'LIVE'

export interface SessionOptions {
  spaceType?: SpaceType
  tradingMode?: TradingMode
}

/**
 * 浏览器 E2E 的公共会话脚手架。
 *
 * 业务页面与测试共用同一套 localStorage 键；这里只预置“首次启动”会打断流程的
 * 一次性状态（模式已选、声明已确认、引导已完成），token 仍由真实登录接口写入。
 */
export async function seedLocalState(page: Page, options: SessionOptions = {}): Promise<void> {
  const { spaceType = 'PERSONAL', tradingMode } = options
  await page.addInitScript(
    ({ space, mode }) => {
      localStorage.setItem('kk_session_mode', 'ONLINE')
      localStorage.setItem('kk_space_type', space)
      localStorage.setItem(
        'kk_disclaimer_accept_v2',
        JSON.stringify({ at: '2026-12-01T00:00:00.000Z', version: 'v2', env: 'web-e2e' })
      )
      localStorage.setItem('kk-desktop-onboarding-done', '1')
      localStorage.setItem('kk-onboarding-done', '1')
      if (mode) localStorage.setItem('kk_quant_trading_mode', mode)
    },
    { space: spaceType, mode: tradingMode }
  )
}

/** 首次启动但“模式尚未选择”：用于模式选择页自身，不能预置 kk_session_mode。 */
export async function seedFirstRun(page: Page): Promise<void> {
  await page.addInitScript(() => {
    localStorage.removeItem('kk_session_mode')
    localStorage.removeItem('kk_token')
    localStorage.setItem(
      'kk_disclaimer_accept_v2',
      JSON.stringify({ at: '2026-12-01T00:00:00.000Z', version: 'v2', env: 'web-e2e' })
    )
    localStorage.setItem('kk-desktop-onboarding-done', '1')
    localStorage.setItem('kk-onboarding-done', '1')
  })
}

/** 单机模式会话：不登录、不带账号归属，用于本机引擎驱动的实盘/模拟运行页。 */
export async function seedStandalone(page: Page, tradingMode: TradingMode = 'LIVE'): Promise<void> {
  await page.addInitScript((mode) => {
    localStorage.setItem('kk_session_mode', 'STANDALONE')
    localStorage.removeItem('kk_token')
    localStorage.removeItem('kk_user_id')
    localStorage.setItem('kk_space_type', '')
    localStorage.setItem(
      'kk_disclaimer_accept_v2',
      JSON.stringify({ at: '2026-12-01T00:00:00.000Z', version: 'v2', env: 'web-e2e' })
    )
    localStorage.setItem('kk-desktop-onboarding-done', '1')
    localStorage.setItem('kk-onboarding-done', '1')
    localStorage.setItem('kk_quant_trading_mode', mode)
  }, tradingMode)
}

/** 兜底拦掉所有真实网络：E2E 只验证前端行为，不依赖网关/本机引擎。 */
export async function mockNoise(page: Page): Promise<void> {
  // 预览服务自身也挂了真实后端代理：漏掉 /system、/auth 等非 /api 前缀时，
  // 请求会打到真实网关并拿到 401，axios 拦截器随后清 token、把人踢回登录页。
  // 因此除文档与静态资源外，浏览器侧 XHR/fetch 一律不外发。
  await page.route('**/*', (route) => {
    const type = route.request().resourceType()
    if (['document', 'script', 'stylesheet', 'image', 'font', 'media'].includes(type)) return route.fallback()
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 200, data: [] }),
    })
  })
  await page.route('**/api/desktop/**', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, data: [] }) })
  )
  await page.route('**/quant/**', (route) => {
    if (route.request().resourceType() === 'document') return route.fallback()
    return route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ code: 200, data: { records: [], items: [], total: 0 } }),
    })
  })
  await page.route('http://127.0.0.1:18788/**', (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ count: 0, items: [], accounts: [], current_slot: 0 }),
    })
  )
}

async function mockLogin(page: Page, spaceType: SpaceType): Promise<void> {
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
          activeSpace: { spaceType },
        },
      }),
    })
  )
  await page.route('**/api/desktop/system/menu/perms', (route) =>
    route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ code: 200, data: [] }) })
  )
}

export async function loginAs(page: Page, options: SessionOptions = {}): Promise<void> {
  const { spaceType = 'PERSONAL', tradingMode } = options
  await seedLocalState(page, { spaceType, tradingMode })
  await mockNoise(page)
  await mockLogin(page, spaceType)
  await page.goto('/login', { waitUntil: 'domcontentloaded' })
  await page.getByPlaceholder('用户名').fill('e2e')
  await page.getByPlaceholder('密码').fill('e2e-pass')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await page.waitForURL('**/workbench')
}
