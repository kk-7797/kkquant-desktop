/**
 * 登录后的默认落点。
 *
 * 深链优先；只有没有可用深链时才看空间类型：
 * - ENTERPRISE -> 企业首页 /home
 * - PERSONAL / COMMUNITY / 空 -> 个人工作台 /workbench
 *
 * 空空间按个人处理，与 stores/user.ts 的 isPersonalMode 保持一致：本项目是个人客户端，
 * activeSpace 为空时不能退成企业壳，否则会出现「个人工作台内容 + 企业图标栏/侧栏」的混搭。
 */
export function resolveLoginLanding(
  spaceType: string | null | undefined,
  wanted?: string | null
): string {
  const fallback = String(spaceType || '').trim().toUpperCase() === 'ENTERPRISE'
    ? '/home'
    : '/workbench'
  if (!wanted || !wanted.startsWith('/')) return fallback
  if (wanted === '/login' || wanted === '/login-entry') return fallback
  return wanted
}
