/**
 * 首页欢迎行状态文案：只根据真实登录/加载/实例状态拼装，不写死「延时 12ms」等伪实时信息。
 */
export interface HomeStatusInput {
  loggedIn: boolean
  loading: boolean
  loadFailed: boolean
  instanceCount: number
  errorCount: number
  pausedCount: number
}

export function homeStatusText(s: HomeStatusInput): string {
  if (!s.loggedIn) return '未登录 · 请先登录以查看实盘数据'
  if (s.loading) return '正在同步实盘数据…'
  if (s.loadFailed) return '实盘连接异常 · 实例列表读取失败'
  if (s.errorCount > 0) return `实盘已连接 · ${s.errorCount} 个实例异常`
  if (s.pausedCount > 0) return `实盘已连接 · ${s.pausedCount} 个实例暂停`
  if (s.instanceCount === 0) return '实盘已连接 · 暂无运行实例'
  return `实盘已连接 · ${s.instanceCount} 个实例运行正常`
}