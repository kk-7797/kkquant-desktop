/**
 * 清除前端本地持久化（只动浏览器 / WebView 存储，不碰本机引擎业务库）。
 *
 * 清除范围：
 *  - 安全存储里的登录凭证 / 会话模式 / 模型偏好 / 订阅权益等（`secureStorage`，`kk_` 前缀）；
 *  - `localStorage` / `sessionStorage` 中本应用的前端键（面板布局、缓存、引导标记、设备标识等）。
 *
 * 本机引擎业务数据（`quant_desk.sqlite3` 与业务 JSON / 备份）由后端
 * `/api/local/ops/purge-all` 端点负责；设置页「一键清除」先调后端清空，再调本函数清前端持久化。
 *
 * 注意：本函数只清持久化，不重置内存中的 Pinia 状态；调用后通常需要重载页面，
 * 让各 store 从空存储重新水合到初始态。
 */
import { secureStorage } from '@/utils/storage'

export function clearLocalPersistedData(): void {
  secureStorage.clear()
  try {
    localStorage.clear()
  } catch {
    // 隐私模式 / 存储不可用时忽略，持久化已尽力清理
  }
  try {
    sessionStorage.clear()
  } catch {
    // 同上
  }
}
