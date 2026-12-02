/**
 * 「检查更新」对话框的状态文案（纯函数，界面不要再自己拼）。
 *
 * 自动更新检查已覆盖单机/在线两种模式：单机模式只请求固定的版本清单，
 * 不携带账号或业务数据，所以不能再把它当成"没检查"。
 *
 * 这里把三种真实情况分开说，并统一导向"手动下载"。
 */
export interface UpdateStatusInput {
  /** 预留：旧调用方仍可能传单机标记；现在不影响检查结论 */
  standalone?: boolean
  /** 检查成功，且确有新版本 */
  available: boolean
  /** 检查请求本身失败（清单未部署 / 网络不通） */
  failed: boolean
}

/** 状态那一行文字 */
export function updateStatusText(input: UpdateStatusInput): string {
  if (input.failed) return '检查更新失败，请稍后重试或到发布页手动下载'
  if (input.available) return '发现新版本'
  return '当前已是最新版本'
}

/** 对话框底部常驻的手动下载说明 */
export const MANUAL_DOWNLOAD_HINT = '自动更新不可用时，可到发布页下载安装包'

/** 手动下载入口按钮文字 */
export const MANUAL_DOWNLOAD_BTN = '打开发布页'
