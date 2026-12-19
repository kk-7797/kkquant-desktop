/**
 * 账号空间类型展示文案（B3-4-3c-3）。
 *
 * 纯函数：只把 spaceType / 是否单机翻成设置页要显示的空间名，不碰 store、请求与路由。
 */

/**
 * 空间类型 → 展示名；类型为空时按模式区分两种原因，避免在线用户误以为登录异常：
 * - 单机模式：本来就没接服务端空间；
 * - 在线模式：登录响应未下发空间类型（个人账号 / 单租户常见），按个人空间形态渲染。
 */
export function spaceLabelText(spaceType: string | null | undefined, isStandalone: boolean): string {
  const t = spaceType ?? ''
  if (t === 'PERSONAL') return '个人空间'
  if (t === 'COMMUNITY') return '社区空间'
  if (t === 'ENTERPRISE') return '企业空间'
  return isStandalone ? '单机模式（未接空间）' : '服务端未下发空间类型（按个人空间处理）'
}
