import { ref } from 'vue'
import { issueLocalConfirmNonce } from '@/api/modules/local'

/**
 * 一次性确认凭据的倒计时（W2-3）。
 *
 * 60 秒是服务端的硬约束；前端这份倒计时只负责"别让人对着一个已经失效的凭据点确认"，
 * 真正的拒绝发生在服务端（nonce_expired / nonce_reused），两边不重复承担同一条规则。
 */
export function useConfirmChallenge() {
  const nonce = ref('')
  const remain = ref(0)
  const error = ref('')
  const refreshing = ref(false)
  let timer: number | null = null

  function stop() {
    if (timer !== null) {
      window.clearInterval(timer)
      timer = null
    }
  }

  async function refresh() {
    refreshing.value = true
    error.value = ''
    try {
      const issued = await issueLocalConfirmNonce()
      nonce.value = issued.nonce
      remain.value = typeof issued.expires_in === 'number' ? issued.expires_in : 60
      stop()
      timer = window.setInterval(() => {
        remain.value -= 1
        if (remain.value <= 0) {
          remain.value = 0
          stop()
          error.value = '确认凭据已超时（60 秒），请重新获取后再确认'
        }
      }, 1000)
    } catch (e) {
      nonce.value = ''
      remain.value = 0
      error.value = e instanceof Error ? e.message : String(e)
    } finally {
      refreshing.value = false
    }
  }

  return { nonce, remain, error, refreshing, refresh, stop }
}
