/**
 * agent-token.ts 契约测试：锁定自助令牌的四条路径与方法。
 *
 * 这四条一旦拼错，表现是「令牌列表能看、轮换却 404」这类只在运维时暴露的问题；
 * 同时交易权限（T）不在自助页开放属于服务端约束，这里只保证前端不会自己去调一个
 * 不存在的「开启交易」端点。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn()
}))

vi.mock('@/api/base', () => ({
  default: { get: mocks.get, post: mocks.post }
}))

import {
  createAgentToken,
  listAgentTokens,
  revokeAgentToken,
  rotateAgentToken
} from './agent-token'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
  mocks.get.mockResolvedValue({ data: { code: 200, data: { items: [], total: 0 } } })
  mocks.post.mockResolvedValue({ data: { code: 200, data: 1 } })
})

describe('agent-token 契约', () => {
  it('列表走 GET /quant/agent/tokens 并透传分页参数', async () => {
    await listAgentTokens({ limit: 20, offset: 40 })
    expect(mocks.get).toHaveBeenCalledWith('/quant/agent/tokens', { params: { limit: 20, offset: 40 } })
  })

  it('签发走 POST /quant/agent/tokens 并原样带请求体', async () => {
    const body = { name: 't1', scopes: ['R', 'W'], expiresAt: '2027-01-01' }
    await createAgentToken(body)
    expect(mocks.post).toHaveBeenCalledWith('/quant/agent/tokens', body)
  })

  it('吊销走 POST /quant/agent/tokens/{id}/revoke', async () => {
    await revokeAgentToken(9)
    expect(mocks.post).toHaveBeenCalledWith('/quant/agent/tokens/9/revoke')
  })

  it('轮换走 POST /quant/agent/tokens/{id}/rotate（tokenId 不变）', async () => {
    await rotateAgentToken(9)
    expect(mocks.post).toHaveBeenCalledWith('/quant/agent/tokens/9/rotate')
  })
})