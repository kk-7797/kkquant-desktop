// Agent 内核的登录态桥接：内核不自持会话，一律从 kk-desktop 的 user store 读，
// 保证与登录页/路由守卫写入的是同一份状态。

import { useUserStore } from '@/stores/user'

export function getToken(): string | null {
  try {
    const token = useUserStore().token
    return token && token !== 'cookie-based' ? token : null
  } catch {
    return null
  }
}

export function getUserId(): string {
  try {
    return String(useUserStore().userId || 'local-user')
  } catch {
    return 'local-user'
  }
}

export function hasRealLogin(): boolean {
  const token = getToken()
  return !!token && !token.startsWith('demo.')
}
