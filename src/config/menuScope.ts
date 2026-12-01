/**
 * 个人客户端（Agent 形态）的可见路由范围。
 *
 * 为什么需要它：kk-desktop 与企业后台共用一套壳与一份 sys_menu 菜单树。
 * 后端已按 client_type 过滤 desktop/app 菜单（PersonalMenuScope），但历史数据
 * 曾把企业菜单批量授权给 desktop，且前端不能假设所有环境的数据都已修正——
 * 因此这里保留路由级兜底：若菜单接口仍返回企业节点，也不注册成真实路由，
 * 避免手敲 /system/user 进入企业页。
 *
 * 规则：个人端只认这里列出的前缀；其余路径既不注册路由，也不放行导航。
 * 新增个人页时，先在这里登记，再写路由；后端 PersonalMenuScope 同步登记。
 */
export const PERSONAL_ROUTE_PREFIXES = [
  '/workbench', // 工作台
  '/agent', // 策略开发 / 策略监控 / 回测 / 模拟盘 / 复盘 / 告警 / 深度分析 / 设置
  '/standalone', // 单机模式首页
  '/guest', // 旧地址（重定向到 /standalone，D5 保留一版）
  '/notice', // 通知中心
  '/account', // 账户设置
  '/quant/backtest', // 回测（V1 明列能力，个人页会深链到这里；/quant 其余页面属企业后台，不能整体放行）
  '/quant/strategy-market' // 策略市场（个人端「策略」汇总页页签 + 直达深链）
] as const

/** 去掉 query / hash 后按前缀边界判断，避免 /agentx 被误判为 /agent */
export function isPersonalRoute(path: string): boolean {
  if (!path) return false
  const pure = path.split('?')[0].split('#')[0]
  return PERSONAL_ROUTE_PREFIXES.some((prefix) => pure === prefix || pure.startsWith(`${prefix}/`))
}

/**
 * 防御性过滤：个人端理论上不加载企业菜单，但若菜单接口以后被复用，
 * 这里保证只有含个人可见节点的分支能活下来。
 */
export function filterMenusForPersonal<T extends { path?: string; children?: T[] }>(menus: T[]): T[] {
  const kept: T[] = []
  for (const menu of menus) {
    const children = menu.children?.length ? filterMenusForPersonal(menu.children) : []
    if (isPersonalRoute(menu.path || '') || children.length) {
      kept.push(children.length ? { ...menu, children } : menu)
    }
  }
  return kept
}
