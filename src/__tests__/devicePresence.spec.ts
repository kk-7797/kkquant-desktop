/**
 * 桌面在场心跳（管理端「在线客户端」数据源）契约测试。
 *
 * 只断言"发出去的东西对不对"：同一台机器必须一直用同一个安装 ID（否则每次启动
 * 都建新行），必须带当前 token，路径与后端 /devices/presence 对齐。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const fetchMock = vi.fn()

vi.mock('@/config/server', () => ({
  platformFetch: (...args: unknown[]) => fetchMock(...args),
  getApiBaseUrl: () => 'https://cloud.example.com'
}))

vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ token: 'jwt-abc', tenantId: 'default' })
}))

import { getDesktopId, reportDevicePresence, reportHeartbeat } from '@/api/modules/mobile-control'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' }
  })
}

beforeEach(() => {
  fetchMock.mockReset()
  localStorage.clear()
})

describe('桌面在场心跳', () => {
  it('POST /quant/relay/user/devices/presence，带 token 与稳定安装 ID', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ code: 0, msg: 'ok', data: { deviceId: 'x' } }))

    await reportDevicePresence()

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('https://cloud.example.com/quant/relay/user/devices/presence')

    const body = JSON.parse(String(init.body)) as Record<string, string>
    expect(body.deviceId).toBe(getDesktopId())
    expect(body.deviceName).toContain('KKQuant')
    expect(init.headers).toMatchObject({
      Authorization: 'Bearer jwt-abc',
      'X-Tenant-Id': 'default'
    })
  })

  it('重复调用复用同一个安装 ID（云端不会堆重复行）', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ code: 0, data: {} }))

    await reportDevicePresence()
    await reportDevicePresence()

    const ids = fetchMock.mock.calls.map((call) => {
      const init = (call as [string, RequestInit])[1]
      return (JSON.parse(String(init.body)) as Record<string, string>).deviceId
    })
    expect(ids[0]).toBe(ids[1])
  })

  it('心跳上报带客户端版本号（在线客户端页「版本」列的数据源）', async () => {
    fetchMock.mockResolvedValue(jsonResponse({ code: 0, data: { status: 'ONLINE' } }))

    await reportHeartbeat('1.0.9')

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('https://cloud.example.com/quant/mobile/agent/heartbeat')
    const body = JSON.parse(String(init.body)) as Record<string, unknown>
    expect(body.appVersion).toBe('1.0.9')
    expect(body.deviceId).toBe(getDesktopId())
  })
})
