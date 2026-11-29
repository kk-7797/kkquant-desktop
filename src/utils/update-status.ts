/**
 * 「检查更新」对话框的状态文案（纯函数，界面不要再自己拼）。
 *
 * 背景（1.0.42）：自动更新链路实际没部署——`tauri.conf.json` 的 endpoints 指向
 * `releases/download/latest/desktop-latest.json`，仓库里没有这个文件；单机模式
 * 又在 `useUpdate.checkUpdate()` 里直接短路返回"无更新"。两边叠加，界面照原样
 * 就会写"当前已是最新版本"——这是谎报，用户点完以为自己是最新的。
 *
 * 这里把三种真实情况分开说，并统一导向"手动下载"。
 */
export interface UpdateStatusInput {
  /** 单机模式：本来不联网，根本没检查 */
  standalone: boolean
  /** 检查成功，且确有新版本 */
  available: boolean
  /** 检查请求本身失败（服务未部署 / 网络不通） */
  failed: boolean
}

/** 状态那一行文字 */
export function updateStatusText(input: UpdateStatusInput): string {
  if (input.failed) return '检查更新失败（自动更新服务未部署），请到发布页手动下载'
  if (input.standalone) return '单机模式不自动检查更新，新版本请到发布页手动下载'
  if (input.available) return '发现新版本'
  return '当前已是最新版本'
}

/** 对话框底部常驻的手动下载说明 */
export const MANUAL_DOWNLOAD_HINT = '自动更新不可用时，可到发布页下载安装包'

/** 手动下载入口按钮文字 */
export const MANUAL_DOWNLOAD_BTN = '打开发布页'
