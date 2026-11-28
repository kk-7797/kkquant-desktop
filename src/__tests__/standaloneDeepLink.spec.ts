/**
 * 单机模式云端深链降级（2026-11-28 深度测试 D-06）。
 *
 * 走查实测：单机模式下手敲/刷新 /quant/strategy-market，旧守卫直接
 * `next('/login-entry')`，页面落回模式入口页，用户会以为「模式被切走了」。
 * 口径：模式不变，只是这个入口需要在线 —— 提示一句，回单机首页，
 * 与「其余非个人端路径回单机首页」的降级一致。
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const router = readFileSync(resolve(__dirname, '../router/index.ts'), 'utf-8')

describe('单机模式云端深链', () => {
  it('单机命中云端专属路径时回单机首页，不丢到 /login-entry', () => {
    const start = router.indexOf('isOnlineOnlyPath(to.path) && userStore.isStandalone')
    expect(start).toBeGreaterThan(-1)
    const block = router.slice(start, start + 420)
    expect(block).toContain("ElMessage.info('策略市场需要在线模式并登录账号')")
    expect(block).toContain("next('/standalone')")
    expect(block).not.toContain("next('/login-entry')")
  })

  it('未登录的在线用户仍按原口径送去登录页', () => {
    expect(router).toContain("isOnlineOnlyPath(to.path) && !userStore.isLogin")
    expect(router).toContain("next('/login')")
  })
})
