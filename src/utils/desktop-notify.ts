/**
 * 桌面通知（W4-1）。只在 P0 用。
 *
 * 不是所有环境都有通知能力：浏览器预览、测试、通知权限被拒都拿不到。
 * 所以返回值必须区分「发出去」「权限被拒」「环境不支持」——界面才能如实告诉
 * 用户"P0 现在只在告警中心里能看到"，而不是静默当成已通知。
 */
export type NotifyResult = 'sent' | 'denied' | 'unavailable'

export async function notifyDesktop(title: string, body: string): Promise<NotifyResult> {
  try {
    const plugin = await import('@tauri-apps/plugin-notification')
    let granted = await plugin.isPermissionGranted()
    if (!granted) {
      const permission = await plugin.requestPermission()
      granted = permission === 'granted'
    }
    if (!granted) return 'denied'
    plugin.sendNotification({ title, body })
    return 'sent'
  } catch {
    // 没有 Tauri 运行时（浏览器 / 单测）或者插件未启用
    return 'unavailable'
  }
}
