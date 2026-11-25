/**
 * 设置写云端的接口形态（IF-15）：
 * 1. 网关支持 PUT 时只发 PUT；
 * 2. 网关回 404/405（尚未升级到 PUT 契约）时回退旧的 POST；
 * 3. 一旦探到不支持，后续保存直接走 POST，不再每次都先撞一次 405。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const put = vi.fn()
const post = vi.fn()

vi.mock('@/api/base', () => ({
  default: { put, post, get: vi.fn() }
}))

async function loadApi() {
  vi.resetModules()
  return import('@/api/modules/user')
}

function notSupported() {
  return Object.assign(new Error('405'), { response: { status: 405, data: { code: 400 } } })
}

beforeEach(() => {
  put.mockReset()
  post.mockReset()
})

describe('putUserSettings 的 PUT/POST 形态', () => {
  it('支持 PUT 时只发 PUT，不回退', async () => {
    put.mockResolvedValue({ data: { code: 200 } })
    const { putUserSettings } = await loadApi()
    await putUserSettings({ 'sync.memory': '1' })

    expect(put).toHaveBeenCalledTimes(1)
    expect(put.mock.calls[0][0]).toBe('/api/desktop/user/settings')
    expect(post).not.toHaveBeenCalled()
  })

  it('网关回 405 时回退 POST，且记住不再撞 PUT', async () => {
    put.mockRejectedValue(notSupported())
    post.mockResolvedValue({ data: { code: 200 } })
    const { putUserSettings } = await loadApi()

    await putUserSettings({ 'sync.memory': '1' })
    await putUserSettings({ 'sync.memory': '0' })

    expect(put).toHaveBeenCalledTimes(1)
    expect(post).toHaveBeenCalledTimes(2)
    expect(post.mock.calls[0][0]).toBe('/api/desktop/user/update-settings')
    // 旧接口是扁平的键值表，不是 { settings: {...} }
    expect(post.mock.calls[0][1]).toEqual({ 'sync.memory': '1' })
  })

  it('422 白名单拒绝不降级成 POST，直接抛给界面', async () => {
    put.mockRejectedValue(Object.assign(new Error('422'), {
      response: { status: 422, data: { detail: { message: '不允许上云的键', unknownKeys: ['bad.key'], secretKeys: [] } } }
    }))
    const { putUserSettings, UserSettingsRejectedError } = await loadApi()

    await expect(putUserSettings({ 'bad.key': '1' })).rejects.toBeInstanceOf(UserSettingsRejectedError)
    expect(post).not.toHaveBeenCalled()
  })
})
