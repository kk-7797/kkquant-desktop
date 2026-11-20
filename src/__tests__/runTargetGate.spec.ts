/**
 * D3 运行目标准入（`local_only` 不能选云端运行）+ 顶部模式徽标。
 *
 * 这两条都是"改名之后口径要一致"的落点：
 *  - 单机模式下策略只在本机，云端运行必须先转存（而不是把权限藏起来让用户猜）；
 *  - 标题栏必须一直显示当前模式，否则用户不知道自己在吃本机还是云端算力。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { setActivePinia, createPinia } from 'pinia'

const push = vi.hoisted(() => vi.fn())

vi.mock('vue-router', () => ({
  useRouter: () => ({ push }),
}))

// stores/user → api 模块 → @/api/base → @/router 会引真实路由（需要 createRouter），
// 而本文件把 vue-router 整个替换掉了，所以把 @/router 一并桩掉。
vi.mock('@/router', () => ({
  default: { push, replace: vi.fn(), back: vi.fn() },
}))

import { checkRunTarget, defaultRunTarget } from '@/config/runTarget'
import { useUserStore } from '@/stores/user'
import ModeBadge from '@/components/layout/ModeBadge.vue'

beforeEach(() => {
  setActivePinia(createPinia())
  push.mockClear()
})

describe('D3 云端运行准入', () => {
  it('本机运行永远可选（两种模式、两种存储状态都一样）', () => {
    for (const isOnline of [true, false]) {
      for (const storageState of ['local_only', 'cloud_linked'] as const) {
        expect(checkRunTarget('local', { storageState, isOnline })).toEqual({ ok: true })
      }
    }
  })

  it('单机模式选云端运行 → 拦下，并要求先切到在线模式', () => {
    const gate = checkRunTarget('cloud', { storageState: 'cloud_linked', isOnline: false })
    expect(gate.ok).toBe(false)
    expect(gate.action).toBe('switch-mode')
    expect(gate.reason).toContain('只在本机')
  })

  it('在线模式但还没转存 → 拦下，并引导"转存"而不是"升级"', () => {
    const gate = checkRunTarget('cloud', { storageState: 'local_only', isOnline: true })
    expect(gate.ok).toBe(false)
    expect(gate.action).toBe('transfer')
    expect(gate.reason).toContain('转存')
    // 转存是显式确认：文案必须让用户知道代码会上云
    expect(gate.reason).toContain('上传')
  })

  it('在线模式 + 已转存 → 放行', () => {
    expect(checkRunTarget('cloud', { storageState: 'cloud_linked', isOnline: true })).toEqual({ ok: true })
  })

  it('默认运行目标：本地优先，只有在线且已转存才默认云端', () => {
    expect(defaultRunTarget({ storageState: 'local_only', isOnline: true })).toBe('local')
    expect(defaultRunTarget({ storageState: 'cloud_linked', isOnline: false })).toBe('local')
    expect(defaultRunTarget({ storageState: 'cloud_linked', isOnline: true })).toBe('cloud')
  })
})

describe('顶部模式徽标', () => {
  it('单机模式显示"单机模式"并说明只在本机', () => {
    const userStore = useUserStore()
    userStore.sessionMode = 'STANDALONE'
    const w = mount(ModeBadge)
    expect(w.text()).toContain('单机模式')
    const tip = w.attributes('title') ?? ''
    expect(tip).toContain('本机')
    expect(tip).toContain('断网可用')
  })

  it('在线模式显示"在线模式"并说明云端/本机都能跑', () => {
    const userStore = useUserStore()
    userStore.sessionMode = 'ONLINE'
    const w = mount(ModeBadge)
    expect(w.text()).toContain('在线模式')
    const tip = w.attributes('title') ?? ''
    expect(tip).toContain('云端')
    expect(tip).toContain('本机')
  })

  it('点击回"选择模式"页，而不是直接切模式（切模式有副作用，要用户确认）', async () => {
    const w = mount(ModeBadge)
    await w.trigger('click')
    expect(push).toHaveBeenCalledWith('/login-entry')
  })
})
