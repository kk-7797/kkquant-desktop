/**
 * 登录页必须有"退回单机"的出口。
 *
 * 背景（真机踩到的）：会话失效时守卫把在线用户送到 `/login`（文档 §会话失效语义，
 * 不许悄悄降级成单机，避免用户以为云端策略丢了）。但上一版登录页只有登录框：
 * 一个只想在本机跑策略的用户，打开客户端就卡在登录页、找不到单机模式入口——
 * 这跟 D1「单机模式不绑账号」直接冲突，也是"点开就要登录"的直接来源。
 *
 * 这条守卫只看源码里那两行是否还在：文案被删掉、或有人把出口改成 `next('/login-entry')`
 * 之外的写法而不带确认，都会被这里抓住。行为层的 switchMode 已由 user store 的用例覆盖。
 */
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

const ROOT = join(process.cwd(), 'src')
const read = (p: string) => readFileSync(join(ROOT, p), 'utf8')
/** 与 noGuestWording 同口径：注释里的历史说明允许保留，只看正文 */
const stripComments = (text: string) =>
  text
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/(^|\s)\/\/[^\n]*/g, '$1')

describe('登录页不是墙：单机模式出口', () => {
  const login = read(join('views', 'Login.vue'))

  it('登录页给出去单机模式的入口，并且走 switchMode（不是只跳路由）', () => {
    expect(login).toContain('改用单机模式')
    expect(login).toContain("switchMode('STANDALONE')")
    expect(login).toContain("router.replace('/standalone')")
  })

  it('已登录/在线态切单机前有代价确认（不静默清 token）', () => {
    expect(login).toContain('ElMessageBox.confirm')
    expect(login).toContain('云端策略在单机模式下不再显示')
  })

  it('另有"返回模式选择"的纯导航出口', () => {
    expect(login).toContain('返回模式选择')
    expect(login).toContain("router.replace('/login-entry')")
  })

  it('"服务器设置"是可聚焦的按钮，不是 div（否则 Tab 走不到、网关地址改不了）', () => {
    // 真机实测：div 版本在登录页按 Tab 会被跳过，键盘用户永远打不开网关设置
    expect(login).toMatch(/<button[^>]*class="server-config-link"/)
    expect(login).not.toMatch(/<div[^>]*class="server-config-link"/)
  })
})

describe('进入页两种模式都可选，并把差别摆出来', () => {
  const entry = read(join('views', 'LoginEntry.vue'))

  it('两卡都叫新口径，且单机卡标明无需登录', () => {
    expect(entry).toContain('单机模式')
    expect(entry).toContain('无需登录，断网可用')
    expect(entry).toContain('在线模式')
    expect(stripComments(entry)).not.toContain('游客')
  })

  it('有对比表，覆盖账号 / 存储 / 运行位置 / 云端算力 / 远程 / 断网 / 同步', () => {
    expect(entry).toContain('le-compare')
    ;['账号', '策略与数据存哪', '策略在哪运行', '云端算力 / 云端回测', '手机远程监控', '断网可用', '数据同步'].forEach(
      (label) => expect(entry).toContain(label)
    )
  })

  it('点卡后标记"本次已选"，否则守卫会一直把人拽回入口页', () => {
    expect(entry).toContain('confirmModeChoice()')
  })

  it('只要在在线模式（含 token 失效态）点单机就先确认', () => {
    expect(entry).toContain('ElMessageBox.confirm')
    expect(entry).toContain("switchMode('STANDALONE')")
  })
})

describe('模式选择页：首次启动先选，之后直接进上次模式', () => {
  it('store 里有一个"本次还没选"的标记，由 readModeChoicePending() 决定', () => {
    const store = read(join('stores', 'user.ts'))
    // 2026-11-17 口径变更：只有**从未选过模式**（本机没有 session_mode）才拦启动；
    // 已存过模式就默认进上次那个模式，入口页靠"主动切换"进入。
    expect(store).toMatch(/modeChoicePending:\s*(true|readModeChoicePending\(\))/)
    expect(store).toContain('confirmModeChoice()')
    expect(store).toContain('hasStoredSessionMode()')
    expect(store).toContain('if (hasStoredSessionMode()) return false')
  })

  it('守卫仍把"尚未选过模式"的人拉回 /login-entry', () => {
    const router = read(join('router', 'index.ts'))
    expect(router).toContain("if (userStore.modeChoicePending && to.path !== '/login-entry')")
  })
})

describe('守卫把未登录（含在线态失效）统一送到进入页，而不是直接落在登录墙', () => {
  it('未登录分支不再按会话模式分流到 /login', () => {
    const router = read(join('router', 'index.ts'))
    expect(router).toContain("next('/login-entry')")
    expect(router).not.toContain("isOnline ? '/login' : '/login-entry'")
  })
})
