/**
 * 单机模式与在线模式「菜单基本一致」的结构约束（2026-11-16 真机反馈）。
 *
 * 用户看到的差异不是配色而是**结构**：单机模式早前落在 `/standalone` 这个独立全屏页，
 * 压根没有左侧六区导航；在线模式走 Layout + PersonalNav 九项。修法是把单机首页套进
 * 同一个壳，菜单/标题栏/状态条共用一套，只有"需要账号/云端"的两项灰显并说明原因。
 *
 * 这里锁住四件事，防止后来人又把它拆回独立页：
 *  1. `/standalone` 的父组件必须是 Layout（不能直接挂页面）；
 *  2. 灰显入口集中在 `STANDALONE_LOCKED_ACTIVITIES`，且只在单机模式下生效；
 *  3. 灰显项点下去只说明原因、不触发 select（否则照样导航到 401 页面）；
 *  4. 守卫在单机模式下放行个人端页面，但把灰显路径与其它非个人路径打回去。
 */
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const SRC = resolve(__dirname, '..')

/** 只取代码，去掉注释：否则注释里提到的话会被当成实现（本项目多次因此误判） */
function readCode(rel: string): string {
  const raw = readFileSync(resolve(SRC, rel), 'utf-8')
  return raw
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/^\s*\/\/.*$/gm, '')
}

describe('单机模式与在线模式共用一个壳', () => {
  it('/standalone 由 Layout 承载，里面才是单机首页', () => {
    const router = readCode('router/index.ts')
    const block = router.slice(router.indexOf("path: '/standalone'"), router.indexOf("path: '/standalone'") + 3000)
    const head = block
    expect(head).toContain("component: () => import('@/views/Layout.vue')")
    expect(head).toContain('children: [')
    expect(head).toContain("views/beginner/BeginnerBoard.vue")
    expect(head).toContain("views/StandaloneHome.vue")
  })

  it('导航高亮把 /standalone 归到「工作台」', () => {
    const nav = readCode('composables/useActivityNav.ts')
    expect(nav).toContain("'/standalone'")
    expect(nav).toContain("setActiveActivity('workbench')")
  })

  it('点菜单不再无条件整页重载（否则内存态丢失会被弹回入口页）', () => {
    const nav = readCode('composables/useActivityNav.ts')
    // 必须先等路由提交完，再判断是否真的没生效
    expect(nav).toContain('router.currentRoute?.value?.path')
    const fn = nav.slice(nav.indexOf('function setActive'))
    const body = fn.slice(0, fn.indexOf('function syncFromRoute'))
    expect(body.indexOf('router.push(target)')).toBeLessThan(body.indexOf('location.replace(target)'))
    // 兜底重载必须放在 setTimeout 里（同步立刻 replace 就是"点一下就整页重载"的老写法）
    expect(body.indexOf('setTimeout(')).toBeLessThan(body.indexOf('location.replace(target)'))
  })

  it('全局 history 兜底在桌面打包态必须关闭（否则每次导航都整页重载）', () => {
    const routerSrc = readCode('router/index.ts')
    expect(routerSrc).toContain('needsHistoryFallback')
    // Tauri 下直接不兜底：地址栏不可见，判错一次的代价就是整页重载
    expect(routerSrc).toMatch(/if \(isTauri\(\)\) return false/)
    // 路由自己已经在目标路径上时也不兜底
    expect(routerSrc).toContain('router.currentRoute.value.path === targetPath')
    // 菜单 composable 同样不能在桌面包里兜底整页替换
    const nav = readCode('composables/useActivityNav.ts')
    expect(nav).toMatch(/if \(isTauri\(\)\) return/)
  })

  it('设置页在单机下不发云侧请求，也不把 401 变成"去登录"', () => {
    const settings = readCode('views/agent/Settings.vue')
    expect(settings).toMatch(/if \(!hasRealLogin\(\)\) \{/)
    // 1.0.43 起 401 决策抽到了 interceptor-rules：这里断言"单机快照被传进去"，
    // 以及规则本身在单机分支返回不跳转（不再锁 base.ts 里的字面 if）
    const base = readCode('api/base.ts')
    expect(base).toContain('standalone: userStore.isStandalone')
    const rules = readCode('api/interceptor-rules.ts')
    expect(rules).toContain('if (input.standalone) return { kind: \'expire\', now: input.now, rememberPath: false, navigateTo: null }')
  })

  it('「已选模式」标记在页面重载后仍有效，但启动仍然是先选', () => {
    const store = readCode('stores/user.ts')
    expect(store).toContain('readModeChoicePending')
    expect(store).toContain("sessionStorage.getItem('kk.modeChoiceConfirmed')")
    expect(store).toContain("sessionStorage.setItem('kk.modeChoiceConfirmed'")
    // 不能用 localStorage / 落盘：那会让"每次启动先选"失效
    expect(store).not.toContain("localStorage.setItem('kk.modeChoiceConfirmed'")
    // 冷启动必须仍然先选：靠"同一个窗口实例"判定，不吃 location.replace 的重载
    expect(store).toContain('RUN_WINDOW_NAME')
    expect(store).toContain('window.name')
  })
})

describe('单机模式灰显入口', () => {
  it('灰显清单只含需要账号/云端的深度分析，且带原因', () => {
    const caps = readCode('config/capabilities.ts')
    expect(caps).toContain('STANDALONE_LOCKED_ACTIVITIES')
    expect(caps).toMatch(/research:\s*\{/)
    // 原因必须写"为什么"，不能只给个名字
    expect(caps).toContain('AI 团队与云端研报需要账号身份')
  })

  it('灰显项在单机模式下才生效，其余模式不灰；测试版由 config/locks.ts 统一关锁', () => {
    const nav = readCode('components/layout/PersonalNav.vue')
    // 口径收在 capabilities 的 navLockedActivities 里，别再让各页面自己判断模式
    expect(nav).toContain('navLockedActivities(')
    expect(readCode('config/capabilities.ts')).toContain('DISABLE_ALL_LOCKS')
    // 角标与灰显样式都要在，菜单结构保持原位
    expect(nav).toContain('需在线')
    expect(nav).toContain('.locked')
  })

  it('点灰显项只提示原因，不触发导航选择', () => {
    const nav = readCode('components/layout/PersonalNav.vue')
    expect(nav).toContain('const locked = lockedActivities.value[id]')
    expect(nav).toContain('ElMessage.info(')
    // onSelect 里必须先 return，再 emit
    const body = nav.slice(nav.indexOf('function onSelect'))
    expect(body.indexOf('return')).toBeLessThan(body.indexOf("emit('select', id)"))
  })

  it('单机模式不去拉云端未读通知（零出网 + 避免 401 提示）', () => {
    const nav = readCode('components/layout/PersonalNav.vue')
    expect(nav).toContain('if (userStore.isStandalone)')
    expect(nav).toContain('unreadNotices.value = 0')
  })
})

describe('守卫：单机模式放行本机页、挡住需账号的页', () => {
  it('单机分支先查灰显路径，再放行个人端路由', () => {
    const router = readCode('router/index.ts')
    const branch = router.slice(router.indexOf('if (userStore.isStandalone)'))
    const body = branch.slice(0, branch.indexOf('if (!userStore.isLogin)'))
    expect(body).toContain('STANDALONE_LOCKED_PATHS.find')
    expect(body).toContain("next('/standalone')")
    expect(body).toContain('isPersonalRoute(to.path)')
    // 顺序：灰显判定必须在放行之前，否则 /agent/analysis 会被放过去
    expect(body.indexOf('STANDALONE_LOCKED_PATHS.find')).toBeLessThan(body.indexOf('isPersonalRoute(to.path)'))
  })

  it('灰显路径与活动 id 一一对应', () => {
    const caps = readCode('config/capabilities.ts')
    expect(caps).toContain("prefix: '/agent/analysis', capKey: 'research'")
    expect(caps).not.toContain("prefix: '/agent/trading'")
  })
})
