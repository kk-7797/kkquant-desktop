import { defineConfig, devices } from '@playwright/test'

/**
 * 浏览器端 E2E 冒烟配置。
 *
 * 只跑 Chromium：桌面端真实外壳是 Tauri/WebView2，但业务页面与浏览器同源，
 * 先用浏览器把「登录 → 工作台 → 模拟实例启停」这条链路守住，再考虑客户端壳。
 * 接口统一由用例内的 page.route 模拟，不依赖本地网关/引擎是否启动。
 */
export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.e2e.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:5184',
    navigationTimeout: 90_000,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: {
    // 预览已构建产物：dev 首次编译全量路由过慢，且 E2E 更接近真实发布包。
    command: 'npm run preview:e2e',
    url: 'http://127.0.0.1:5184',
    reuseExistingServer: true,
    timeout: 120_000,
  },
})
