import { describe, it, expect } from 'vitest'
import { updateStatusText, MANUAL_DOWNLOAD_HINT } from '@/utils/update-status'

describe('updateStatusText', () => {
  it('单机模式不谎报"已是最新"', () => {
    const text = updateStatusText({ standalone: true, available: false, failed: false })
    expect(text).not.toContain('已是最新')
    expect(text).toContain('单机模式')
    expect(text).toContain('手动下载')
  })

  it('检查失败时说明服务未部署，而不是让用户去查网络', () => {
    const text = updateStatusText({ standalone: false, available: false, failed: true })
    expect(text).toContain('自动更新服务未部署')
    expect(text).not.toContain('已是最新')
  })

  it('有更新时只说发现新版本', () => {
    expect(updateStatusText({ standalone: false, available: true, failed: false })).toBe('发现新版本')
  })

  it('在线模式真检查过且没更新，才允许说已是最新', () => {
    expect(updateStatusText({ standalone: false, available: false, failed: false })).toBe('当前已是最新版本')
  })

  it('失败优先于单机：单机但请求也炸了，也要说失败', () => {
    const text = updateStatusText({ standalone: true, available: false, failed: true })
    expect(text).toContain('失败')
  })

  it('手动下载说明是固定口径', () => {
    expect(MANUAL_DOWNLOAD_HINT).toContain('发布页')
  })
})
