/**
 * runtime.ts 本机运行时域单测：端口/token 解析、缓存、自检判空与包列表/环境选择归一。
 * invoke 整体替身；模块级缓存用 resetModules 逐用例隔离。
 * （invoke 抛错的防御性回退分支与非法值回退收敛到同一默认值，由既有链路测试覆盖，此处不重复。）
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const invokeMock = vi.fn()
vi.mock('@tauri-apps/api/core', () => ({ invoke: (...args: unknown[]) => invokeMock(...args) }))

async function loadRuntime() {
  vi.resetModules()
  return await import('./runtime')
}

beforeEach(() => invokeMock.mockReset())

describe('getLocalBase 端口解析', () => {
  it('invoke 返回合法端口时拼 127.0.0.1 地址', async () => {
    invokeMock.mockResolvedValue(9999)
    const { getLocalBase } = await loadRuntime()
    expect(await getLocalBase()).toBe('http://127.0.0.1:9999')
  })

  it.each([0, -1, 65536, '18788'] as unknown[])('非法端口 %p 回退默认 18788', async (port) => {
    invokeMock.mockResolvedValue(port)
    const { getLocalBase } = await loadRuntime()
    expect(await getLocalBase()).toBe('http://127.0.0.1:18788')
  })
})

describe('getLocalToken 解析与缓存', () => {
  it('invoke 返回字符串作为 token', async () => {
    invokeMock.mockResolvedValue('secret-token')
    const { getLocalToken } = await loadRuntime()
    expect(await getLocalToken()).toBe('secret-token')
  })

  it('首次取到后走缓存，不再重复 invoke', async () => {
    invokeMock.mockResolvedValue('cached-token')
    const { getLocalToken } = await loadRuntime()
    await getLocalToken()
    await getLocalToken()
    const tokenCalls = invokeMock.mock.calls.filter((c) => c[0] === 'get_local_ai_token')
    expect(tokenCalls).toHaveLength(1)
  })
})

describe('diagnoseLocalRuntime 自检判空', () => {
  it('返回自检文本（trim 仅用于判空，原文不裁剪）', async () => {
    invokeMock.mockResolvedValue('  venv 就绪｜端口 18788 健康  ')
    const { diagnoseLocalRuntime } = await loadRuntime()
    expect(await diagnoseLocalRuntime()).toBe('  venv 就绪｜端口 18788 健康  ')
  })

  it('空文本提示自检没有返回内容', async () => {
    invokeMock.mockResolvedValue('   ')
    const { diagnoseLocalRuntime } = await loadRuntime()
    expect(await diagnoseLocalRuntime()).toBe('自检没有返回内容')
  })
})

describe('包列表与环境选择归一', () => {
  it('已装包/离线 wheels 数组原样返回', async () => {
    invokeMock.mockImplementation(async (cmd: string) =>
      cmd === 'list_installed_packages' ? [{ name: 'pandas', version: '3.1.1' }] : ['pandas.whl'])
    const { listInstalledPackages, listBundledWheels } = await loadRuntime()
    expect(await listInstalledPackages()).toEqual([{ name: 'pandas', version: '3.1.1' }])
    expect(await listBundledWheels()).toEqual(['pandas.whl'])
  })

  it('getPythonChoice 透传环境信息', async () => {
    invokeMock.mockResolvedValue({ mode: 'bundled', venv_ready: true })
    const { getPythonChoice } = await loadRuntime()
    expect(await getPythonChoice()).toMatchObject({ mode: 'bundled', venv_ready: true })
  })
})
