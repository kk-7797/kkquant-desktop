/**
 * broker.ts 券商凭证 API 契约测试：锁定路径、方法、body 透传，并验证 unwrapApi 解包。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}))

vi.mock('@/api/base', () => ({
  default: { get: mocks.get, post: mocks.post },
}))

import { brokerApi } from './broker'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
  mocks.get.mockResolvedValue({ data: { code: 200, data: [] } })
  mocks.post.mockResolvedValue({ data: { code: 200, data: 1 } })
})

describe('通道目录与健康', () => {
  it('supported / channels / trade-channels / credentials 各走独立 GET 路径', async () => {
    await brokerApi.listSupported()
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/broker/supported')
    await brokerApi.getChannels()
    expect(mocks.get.mock.calls[1][0]).toBe('/quant/broker/channels')
    await brokerApi.getTradeChannels()
    expect(mocks.get.mock.calls[2][0]).toBe('/quant/broker/trade-channels')
    await brokerApi.listCredentials()
    expect(mocks.get.mock.calls[3][0]).toBe('/quant/broker/credentials')
  })

  it('解包后返回 data 内层业务值', async () => {
    mocks.get.mockResolvedValue({ data: { code: 200, data: ['relay', 'guling'] } })
    const list = await brokerApi.listSupported()
    expect(list).toEqual(['relay', 'guling'])
  })
})

describe('凭证绑定与资金持仓', () => {
  it('createCredential 发 POST 并透传凭证体', async () => {
    const body = { brokerName: 'relay', accountId: '888888', isActive: true }
    await brokerApi.createCredential(body)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/broker/credential')
    expect(mocks.post.mock.calls[0][1]).toEqual(body)
  })

  it('deactivateCredential 走 credential/{id}/deactivate POST', async () => {
    await brokerApi.deactivateCredential(12)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/broker/credential/12/deactivate')
  })

  it('余额与持仓路径带凭证 id', async () => {
    await brokerApi.getCredentialBalance(12)
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/broker/credentials/12/balance')
    await brokerApi.getCredentialPositions(12)
    expect(mocks.get.mock.calls[1][0]).toBe('/quant/broker/credentials/12/positions')
  })
})
