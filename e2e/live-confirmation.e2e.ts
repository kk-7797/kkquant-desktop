import { expect, test } from '@playwright/test'
import { mockNoise, seedStandalone } from './support/session'

/**
 * 实盘启动确认卡：真实资金必须有独立的风险说明与显式勾选，不能和模拟盘共用一套确认。
 * 单机模式才走本机 RunsView；在线模式的运行页由服务端实例列表接管，不提供此启动弹窗。
 * 本机策略/账户故意返回空，确保断言的是“没有策略也不放开实盘闸门”，而不是按钮偶然可点。
 */
test.describe('实盘启动确认卡', () => {
  test('实盘默认未勾选且禁用，切回模拟盘后确认卡消失', async ({ page }) => {
    await seedStandalone(page, 'LIVE')
    await mockNoise(page)

    await page.goto('/agent/runs', { waitUntil: 'domcontentloaded' })
    await expect(page.getByRole('button', { name: '启动运行', exact: true }).first()).toBeVisible()
    await page.getByRole('button', { name: '启动运行', exact: true }).first().click()

    const dialog = page.locator('.el-dialog.start-dialog')
    await expect(dialog).toBeVisible()

    // 不同入口可能默认模拟/实盘；统一切到实盘分支再断言。
    await dialog.getByText('实盘 · 真实资金', { exact: true }).click()
    await expect(dialog).toContainText('启动实盘运行（真实资金）')
    await expect(dialog.getByText('实盘运行说明')).toBeVisible()
    await expect(dialog).toContainText('真实资金下单')
    await expect(dialog).toContainText('通道未就绪时拒绝启动与下单')

    const confirm = dialog.locator('.el-checkbox').filter({ hasText: '我已确认通道、标的与资金无误' })
    await expect(confirm).not.toHaveClass(/is-checked/)

    const start = dialog.getByRole('button', { name: '确认启动实盘' })
    await expect(start).toBeDisabled()
    await confirm.click()
    await expect(confirm).toHaveClass(/is-checked/)
    // 勾选只解除风险闸门；没有已发布策略仍然不能启动。
    await expect(dialog).toContainText('本机还没有策略')
    await expect(start).toBeDisabled()

    await dialog.getByText('模拟盘', { exact: true }).last().click()
    await expect(dialog).toContainText('启动模拟运行')
    await expect(dialog.getByText('模拟运行说明')).toBeVisible()
    await expect(dialog.getByText('实盘运行说明')).toHaveCount(0)
    await expect(dialog.getByRole('checkbox', { name: /我已确认通道/ })).toHaveCount(0)
  })
})
