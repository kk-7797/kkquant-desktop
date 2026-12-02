/**
 * W8-2 单机模式业务数据不出网 / 崩溃日志本地化 / 遥测默认关闭 / 模式迁移。
 *
 * 这里守的是"没有的东西不要再被加回来"：没有遥测 SDK、崩溃报告只写本地、
 * 单机启动只允许请求固定版本清单，不能把账号、策略、账本或机器标识带出去。
 *
 * 另加两组改名后必须成立的断言：
 *  - 旧值（GUEST/SIGNED_IN）能映射到 STANDALONE/ONLINE，升级不丢模式；
 *  - 切到单机模式必须清掉 token（否则"单机态带着能联网的 token"，T21 直接红）。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { setActivePinia, createPinia } from 'pinia'

vi.mock('@/composables/useTauri', () => ({
  isTauri: vi.fn(() => true),
  invoke: vi.fn(),
  listen: vi.fn().mockResolvedValue(vi.fn()),
}))

import { invoke } from '@/composables/useTauri'
import { useUpdate } from '@/composables/useUpdate'
import { useUserStore } from '@/stores/user'
import { secureStorage } from '@/utils/storage'
import { getOwnerContext } from '@/config/ownerContext'

const ROOT = process.cwd()
const read = (rel: string) => readFileSync(join(ROOT, rel), 'utf8')

beforeEach(() => {
  setActivePinia(createPinia())
  vi.clearAllMocks()
  localStorage.clear()
  secureStorage.remove('token')
  secureStorage.remove('user_id')
  secureStorage.remove('session_mode')
})

describe('遥测默认关闭', () => {
  it('依赖里没有任何埋点 / 崩溃上报 SDK', () => {
    const pkg = JSON.parse(read('package.json')) as {
      dependencies?: Record<string, string>
      devDependencies?: Record<string, string>
    }
    const names = [...Object.keys(pkg.dependencies ?? {}), ...Object.keys(pkg.devDependencies ?? {})]
    const banned = names.filter((n) =>
      /sentry|bugsnag|umeng|google-analytics|gtag|posthog|mixpanel|matomo|baidu-stat/i.test(n),
    )
    expect(banned).toEqual([])
  })
})

describe('崩溃日志本地化', () => {
  it('crash-report.json 写在本地 data 目录的 logs 下', () => {
    const rs = read('src-tauri/src/commands/crash_report.rs')
    expect(rs).toContain('crash-report.json')
    expect(rs).toContain('logs')
    expect(rs).toContain('dirs::data_dir()')
  })

  it('崩溃报告不带上报通道（没有 HTTP 客户端）', () => {
    const rs = read('src-tauri/src/commands/crash_report.rs')
    const banned = ['reqwest', 'ureq', 'hyper::', 'http::', 'tauri_plugin_http']
    for (const word of banned) expect(rs.includes(word)).toBe(false)
  })
})

describe('单机模式业务数据不出网', () => {
  it('单机启动只请求固定版本清单，不携带账号或业务数据', async () => {
    const userStore = useUserStore()
    userStore.sessionMode = 'STANDALONE'
    const { checkOnStartup } = useUpdate()
    await checkOnStartup()
    expect(invoke).toHaveBeenCalledTimes(1)
    expect(invoke).toHaveBeenCalledWith('check_update')
  })

  it('默认会话就是单机模式：没登录的人不会因为"模式未设置"漏出去', () => {
    const userStore = useUserStore()
    expect(userStore.sessionMode).toBe('STANDALONE')
    expect(userStore.isStandalone).toBe(true)
    expect(userStore.isLogin).toBe(false)
  })
})

describe('改名后的模式迁移', () => {
  it('旧值 GUEST 映射成 STANDALONE', () => {
    secureStorage.set('session_mode', 'GUEST')
    setActivePinia(createPinia())
    const userStore = useUserStore()
    expect(userStore.sessionMode).toBe('STANDALONE')
    // 读的时候会写回新值，下次启动不用再映射
    expect(secureStorage.get('session_mode')).toBe('STANDALONE')
  })

  it('旧值 SIGNED_IN 映射成 ONLINE', () => {
    secureStorage.set('session_mode', 'SIGNED_IN')
    secureStorage.set('token', 'tok-legacy')
    setActivePinia(createPinia())
    expect(useUserStore().sessionMode).toBe('ONLINE')
  })

  it('旧安装有 token 却没存模式 → 按 ONLINE，不能以单机态带着 token 联网', () => {
    secureStorage.set('token', 'tok-legacy')
    setActivePinia(createPinia())
    const userStore = useUserStore()
    expect(userStore.sessionMode).toBe('ONLINE')
    expect(userStore.isStandalone).toBe(false)
  })
})

describe('模式切换不串账', () => {
  it('在线 → 单机：清 token、清账号，归属回落到 STANDALONE', () => {
    const userStore = useUserStore()
    userStore.sessionMode = 'ONLINE'
    userStore.token = 'tok'
    userStore.userId = 'u-1'
    userStore.tenantId = 't-old'
    secureStorage.set('tenant_id', 't-old')
    userStore.syncOwnerContext()
    expect(getOwnerContext()).toEqual({ scope: 'ACCOUNT', id: 'u-1' })

    userStore.switchMode('STANDALONE')

    expect(userStore.token).toBe('')
    expect(userStore.userId).toBe('')
    // 租户必须一起清：useQuantStream 直接读落盘的 kk_tenant_id 做跨租户判定，
    // 残留旧值会把新会话事件误判成跨租户丢掉，设置页也会显示上一个账号的租户。
    expect(userStore.tenantId).toBe('default')
    expect(secureStorage.get('tenant_id')).toBeNull()
    expect(secureStorage.get('token')).toBeNull()
    expect(secureStorage.get('session_mode')).toBe('STANDALONE')
    expect(getOwnerContext()).toEqual({ scope: 'STANDALONE', id: '' })
  })

  it('单机 → 在线登录：setToken 落 ONLINE 并带账号归属', () => {
    const userStore = useUserStore()
    userStore.switchMode('ONLINE')
    userStore.setUserInfo({ userId: 'u-2', username: 'u', nickname: 'n', tenantId: 'default' })
    userStore.setToken('tok-2')
    expect(userStore.sessionMode).toBe('ONLINE')
    expect(getOwnerContext()).toEqual({ scope: 'ACCOUNT', id: 'u-2' })
  })
})

describe('/standalone 是单机模式专属页', () => {
  const router = read(join('src', 'router', 'index.ts'))

  it('在线用户手敲 /standalone 被挡在 noAuth 放行之前', () => {
    // 这条是源码级守卫：真正 mount 路由需要浏览器 history，这里只守"顺序不能反"——
    // 一旦有人把模式校验挪到 noAuth 放行之后，在线用户就又能误入单机页。
    // 守卫用前缀匹配（/standalone/chat-desk 等子页同样属于单机模式）
    const guardCheck = router.indexOf("to.path.startsWith('/standalone') && !userStore.isStandalone")
    const noAuthAllow = router.indexOf('if (to.meta.noAuth)')
    expect(guardCheck, '必须有 /standalone 的模式校验').toBeGreaterThan(-1)
    expect(noAuthAllow, 'noAuth 放行仍在').toBeGreaterThan(-1)
    expect(guardCheck, '模式校验必须在 noAuth 放行之前').toBeLessThan(noAuthAllow)
    // 在线已登录回工作台、token 失效回入口页，两种落点都要在
    expect(router).toContain("next(userStore.isLogin ? '/workbench' : '/login-entry')")
  })
})
