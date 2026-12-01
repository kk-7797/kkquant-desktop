// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'

const ensureMock = vi.hoisted(() => vi.fn())
vi.mock('@/api/modules/quantAccount', () => ({ quantAccountApi: { ensure: ensureMock } }))

import {
  readSlotCloudMap,
  writeSlotCloudMap,
  linkOfSlot,
  dropSlotLink,
  slotOfCloudAccount,
  claimLocalAccountToCloud,
  claimAllLocalAccounts,
} from '@/utils/account-claim'

beforeEach(() => {
  localStorage.clear()
  ensureMock.mockReset()
})

describe('slot ↔ 云端账户映射缓存', () => {
  it('空存储 / 坏 JSON / 非对象归一为空映射', () => {
    expect(readSlotCloudMap()).toEqual({})
    localStorage.setItem('kk.account.slotCloudMap', '{oops')
    expect(readSlotCloudMap()).toEqual({})
    localStorage.setItem('kk.account.slotCloudMap', '"str"')
    expect(readSlotCloudMap()).toEqual({})
  })

  it('写入后可按 slot 读出，反查云端账户', () => {
    writeSlotCloudMap({
      '2': { cloudAccountId: 7, accountNo: 'ACC-LIVE-7', masked: '****8888', brokerSlot: '2', name: '主账户', at: 1 },
    })
    expect(linkOfSlot(2)).toMatchObject({ cloudAccountId: 7 })
    expect(linkOfSlot('2')).toMatchObject({ cloudAccountId: 7 })
    expect(linkOfSlot(undefined)).toBeNull()
    expect(linkOfSlot('')).toBeNull()
    expect(slotOfCloudAccount(7)).toMatchObject({ slot: 2, accountNo: 'ACC-LIVE-7' })
    expect(slotOfCloudAccount(undefined)).toBeNull()
    expect(slotOfCloudAccount(999)).toBeNull()
  })

  it('dropSlotLink 删除命中项，未命中不写回', () => {
    writeSlotCloudMap({ '1': { cloudAccountId: 1, at: 1 }, '2': { cloudAccountId: 2, at: 1 } })
    dropSlotLink(1)
    expect(linkOfSlot(1)).toBeNull()
    expect(linkOfSlot(2)).not.toBeNull()
  })
})

describe('claimLocalAccountToCloud 认领', () => {
  it('缺券商或账号直接跳过，不调用云端 ensure', async () => {
    expect(await claimLocalAccountToCloud({ slot: 1, broker: '', account_no: 'A' })).toBeNull()
    expect(await claimLocalAccountToCloud({ slot: 1, broker: 'fqgate', account_no: '' })).toBeNull()
    expect(ensureMock).not.toHaveBeenCalled()
  })

  it('有身份时调用 ensure 并把结果写入 slot 映射，名称回退本机名', async () => {
    ensureMock.mockResolvedValue({
      accountId: 7, accountNo: 'ACC-LIVE-7', accountName: '云端名',
      brokerAccountMasked: '****8888', brokerSlot: '2',
    })
    const link = await claimLocalAccountToCloud({ slot: 2, name: '本机名', broker: 'fqgate', account_no: '8888', capital: 10000 })
    expect(link).toMatchObject({ cloudAccountId: 7, accountNo: 'ACC-LIVE-7', masked: '****8888', brokerSlot: '2', name: '云端名' })
    expect(ensureMock).toHaveBeenCalledWith(expect.objectContaining({
      broker: 'fqgate', accountNo: '8888', slot: '2', accountType: 'LIVE', originKind: 'LOCAL',
    }))
    expect(linkOfSlot(2)).toEqual(expect.objectContaining({ cloudAccountId: 7 }))
  })

  it('云端未回账户名时回退本机名', async () => {
    ensureMock.mockResolvedValue({ accountId: 9, accountNo: 'ACC-9' })
    const link = await claimLocalAccountToCloud({ slot: 3, name: '本机名', broker: 'guling', account_no: '6666' })
    expect(link?.name).toBe('本机名')
  })
})

describe('claimAllLocalAccounts 批量认领', () => {
  it('并发认领，单条失败不影响其他条，成功/失败 slot 分流', async () => {
    ensureMock.mockImplementation((req: { accountNo?: string }) =>
      req.accountNo === '1111'
        ? Promise.resolve({ accountId: 11, accountNo: 'A' })
        : Promise.reject(new Error('boom')))
    const result = await claimAllLocalAccounts([
      { slot: 1, broker: 'fqgate', account_no: '1111' },
      { slot: 2, broker: 'fqgate', account_no: '2222' },
    ])
    expect(result).toMatchObject({ claimed: [1], failed: [2] })
  }, 30000)
})
