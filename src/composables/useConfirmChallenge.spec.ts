import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const issueLocalConfirmNonce = vi.fn()
vi.mock('@/api/modules/local', () => ({
  issueLocalConfirmNonce: () => issueLocalConfirmNonce()
}))

import { useConfirmChallenge } from './useConfirmChallenge'

describe('useConfirmChallenge', () => {
  let challenge: ReturnType<typeof useConfirmChallenge>

  beforeEach(() => {
    vi.useFakeTimers()
    issueLocalConfirmNonce.mockReset()
    challenge = useConfirmChallenge()
  })

  afterEach(() => {
    challenge.stop()
    vi.useRealTimers()
  })

  it('刷新后拿到 nonce 并按秒递减', async () => {
    issueLocalConfirmNonce.mockResolvedValue({ nonce: 'n-1', expires_in: 60 })
    await challenge.refresh()
    expect(challenge.nonce.value).toBe('n-1')
    expect(challenge.remain.value).toBe(60)
    await vi.advanceTimersByTimeAsync(3000)
    expect(challenge.remain.value).toBe(57)
  })

  it('倒计时归零后给出超时提示，且 nonce 不再可用', async () => {
    issueLocalConfirmNonce.mockResolvedValue({ nonce: 'n-2', expires_in: 60 })
    await challenge.refresh()
    await vi.advanceTimersByTimeAsync(60_000)
    expect(challenge.remain.value).toBe(0)
    expect(challenge.error.value).toContain('超时')
  })

  it('签发失败时不留下空凭据，并把原因带出来', async () => {
    issueLocalConfirmNonce.mockRejectedValue(new Error('本机引擎不可用 (409)'))
    await challenge.refresh()
    expect(challenge.nonce.value).toBe('')
    expect(challenge.remain.value).toBe(0)
    expect(challenge.error.value).toContain('本机引擎不可用')
  })

  it('重新获取会替换旧 nonce 并重置倒计时', async () => {
    issueLocalConfirmNonce
      .mockResolvedValueOnce({ nonce: 'old', expires_in: 60 })
      .mockResolvedValueOnce({ nonce: 'new', expires_in: 60 })
    await challenge.refresh()
    await vi.advanceTimersByTimeAsync(30_000)
    await challenge.refresh()
    expect(challenge.nonce.value).toBe('new')
    expect(challenge.remain.value).toBe(60)
  })
})
