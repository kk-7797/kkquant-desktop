/**
 * 自动更新检查的「每天一次」节流。
 *
 * 客户端每次启动都检查版本太频繁：用户一天内反复开关窗口，会把更新服务
 * 打成不必要的轮询。这里按本地日期记一个标记，同一天只自动检查一次；
 * 菜单里的「检查更新」仍走手动检查，不受这个标记限制。
 */

export const UPDATE_CHECK_DATE_KEY = 'kk:update:last-check-date'

type ReadableStorage = Pick<Storage, 'getItem'>
type WritableStorage = Pick<Storage, 'setItem'>

/** 本地时区的 YYYY-MM-DD，不能用 toISOString（那是 UTC，会跨日算错） */
export function localDateKey(now: Date = new Date()): string {
  const year = now.getFullYear()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

/** 今天是否已经自动检查过（存储不可用时按「没检查过」处理） */
export function hasCheckedUpdateToday(
  now: Date = new Date(),
  storage?: ReadableStorage
): boolean {
  try {
    const target = storage ?? localStorage
    return target.getItem(UPDATE_CHECK_DATE_KEY) === localDateKey(now)
  } catch {
    return false
  }
}

/** 记录今天已自动检查；写失败不影响更新主流程 */
export function markUpdateCheckedToday(
  now: Date = new Date(),
  storage?: WritableStorage
): void {
  try {
    const target = storage ?? localStorage
    target.setItem(UPDATE_CHECK_DATE_KEY, localDateKey(now))
  } catch {
    // 隐私模式 / 存储配额满：不阻塞检查，最多下次启动再查一次
  }
}
