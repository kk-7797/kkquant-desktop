/**
 * W6-4 存量入口处置（桌面端）：不留灰显占位。
 *
 * `views/PlaceholderPage.vue` 是最后一个"该功能正在开发中，敬请期待"页面，
 * 而 `router/dynamic.ts` 早就改成落到 `ModuleWorkspace` 了，所以它是一份死代码。
 * 这份测试守两件事：views 目录里不再有占位文案；模块路由缺少组件时仍能落地（不是 404）。
 */
import { describe, expect, it } from 'vitest'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'

import { generateRoutes, type SysMenu } from '@/router/dynamic'

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    const st = statSync(p)
    if (st.isDirectory()) walk(p, out)
    else if (/\.vue$/.test(name) && !name.endsWith('.spec.ts')) out.push(p)
  }
  return out
}

describe('桌面端不再有占位页文案', () => {
  it('views 下所有 .vue 都没有"敬请期待/即将上线/暂未开放"', () => {
    const hits: string[] = []
    for (const file of walk(join(process.cwd(), 'src/views'))) {
      const text = readFileSync(file, 'utf8')
      if (/敬请期待|即将上线|暂未开放|coming soon/i.test(text)) hits.push(file)
    }
    expect(hits).toEqual([])
  })

  it('菜单缺组件时仍注册路由（落到 ModuleWorkspace），不留 404', () => {
    const menus: SysMenu[] = [
      {
        menuId: 9001,
        menuName: '未接后端的模块',
        parentId: 0,
        path: '/agent/unwired',
        menuType: 'C',
        visible: '1',
      },
    ]
    const routes = generateRoutes(menus)
    expect(routes).toHaveLength(1)
    expect(routes[0].component).toBeTruthy()
  })
})
