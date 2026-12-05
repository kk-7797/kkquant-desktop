import { expect, test } from '@playwright/test'
import { mockNoise, seedFirstRun } from './support/session'

/**
 * 首次启动的模式选择：不预置 kk_session_mode，确保真的落在 /login-entry。
 * 只 mock 兜底网络，模式卡、云端说明弹窗、路由跳转都走真实代码。
 */
test.describe('启动模式选择', () => {
  test.beforeEach(async ({ page }) => {
    await seedFirstRun(page)
    await mockNoise(page)
  })

  test('单机模式无需登录，直接进单机首页', async ({ page }) => {
    await page.goto('/login-entry', { waitUntil: 'domcontentloaded' })

    await expect(page.getByText('KKQuant', { exact: true }).first()).toBeVisible()
    await expect(page.locator('.le-standalone')).toContainText('单机模式')
    await expect(page.locator('.le-online')).toContainText('在线模式')

    await page.locator('.le-standalone').click()
    await page.waitForURL('**/standalone')
    await expect(page).toHaveURL(/\/standalone$/)
    await expect(page.getByPlaceholder('用户名')).toHaveCount(0)
  })

  test('在线模式先说明云端未部署，确认后才进登录', async ({ page }) => {
    await page.goto('/login-entry', { waitUntil: 'domcontentloaded' })
    await page.locator('.le-online').click()

    const dialog = page.getByRole('dialog', { name: '云端服务还没部署' })
    await expect(dialog).toBeVisible()
    await expect(dialog).toContainText('云端运行、云端回测、托管、手机远程')
    await expect(dialog).toContainText('本机功能不受影响')

    await dialog.getByRole('button', { name: '仍然登录在线模式' }).click()
    await page.waitForURL('**/login')
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.getByPlaceholder('用户名')).toBeVisible()
  })
})
