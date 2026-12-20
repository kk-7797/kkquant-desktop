/** Workbench 错误文案统一口径：接口拒绝原因可能是 Error 也可能不是 */
export function workbenchErrorText(reason: unknown): string {
  return reason instanceof Error ? reason.message : String(reason ?? '未知错误')
}