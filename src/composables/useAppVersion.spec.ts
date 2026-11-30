import { beforeEach, describe, expect, it, vi } from 'vitest'

const tauri = vi.hoisted(() => ({ invoke: vi.fn(), isTauri: { value: false } }))
vi.mock('./useTauri', () => ({
  invoke: tauri.invoke,
  isTauri: () => tauri.isTauri.value,
}))

import { useAppVersion } from './useAppVersion'

beforeEach(() => {
  tauri.invoke.mockReset()
  tauri.isTauri.value = false
})

describe('useAppVersion', () => {
  it('非 Tauri 环境版本保持未知', async () => {
    const { version, loadVersion } = useAppVersion()
    await loadVersion()
    expect(version.value).toBe('未知版本')
    expect(tauri.invoke).not.toHaveBeenCalled()
  })

  it('Tauri 环境取回版本号', async () => {
    tauri.isTauri.value = true
    tauri.invoke.mockResolvedValue('2.4.1')
    const { version, loadVersion } = useAppVersion()
    await loadVersion()
    expect(version.value).toBe('2.4.1')
    expect(tauri.invoke).toHaveBeenCalledWith('get_app_version')
  })

  it('取回失败回退未知版本', async () => {
    tauri.isTauri.value = true
    tauri.invoke.mockRejectedValue(new Error('boom'))
    const { version, loadVersion } = useAppVersion()
    await loadVersion()
    expect(version.value).toBe('未知版本')
  })
})
