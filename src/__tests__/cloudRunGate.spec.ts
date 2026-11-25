import { describe, expect, it } from 'vitest'
import { cloudLeaseBlockReason } from '@/config/cloudRunGate'

describe('云端运行拦截（转存 / 取消转存）', () => {
  it('云端持有有效租约 → 拦住并说清剩余时间', () => {
    expect(
      cloudLeaseBlockReason({ active: true, holderKind: 'CLOUD', remainSeconds: 42 }, '取消转存')
    ).toContain('正在云端运行')
    expect(
      cloudLeaseBlockReason({ active: true, holderKind: 'cloud', remainSeconds: 42 }, '取消转存')
    ).toContain('42s')
  })

  it('本机持有租约不拦（转存不动运行权）', () => {
    expect(
      cloudLeaseBlockReason({ active: true, holderKind: 'LOCAL', remainSeconds: 30 }, '转存到云端')
    ).toBe('')
  })

  it('无租约 / 已失效 → 放行', () => {
    expect(cloudLeaseBlockReason(null, '转存到云端')).toBe('')
    expect(cloudLeaseBlockReason({ active: false, holderKind: 'CLOUD' }, '转存到云端')).toBe('')
  })

  it('剩余时间缺失时仍给出可读理由', () => {
    expect(cloudLeaseBlockReason({ active: true, holderKind: 'CLOUD' }, '取消转存')).toContain(
      '租约仍有效'
    )
  })
})
