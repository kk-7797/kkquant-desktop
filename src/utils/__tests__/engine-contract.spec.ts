import { describe, expect, it } from 'vitest'
import { REQUIRED_API_CONTRACT, engineContractState } from '../engine-contract'

describe('engineContractState', () => {
  it('契约版本达标（2）不算旧', () => {
    const s = engineContractState({ api_contract: 2 })
    expect(s.stale).toBe(false)
    expect(s.contract).toBe(2)
    expect(s.label).toBe('')
  })

  it('高于期望（未来版本）也放行，不误报', () => {
    expect(engineContractState({ api_contract: 3 }).stale).toBe(false)
  })

  it('旧包不带字段 → 判为需更新（不能当成达标）', () => {
    const s = engineContractState({})
    expect(s.stale).toBe(true)
    expect(s.contract).toBeNull()
    expect(s.label).toBe('引擎需更新')
    expect(s.detail).toContain('版本冲突拦截')
  })

  it('一期版本（1）小于期望 → 判为需更新', () => {
    const s = engineContractState({ api_contract: 1 })
    expect(s.stale).toBe(true)
    expect(s.contract).toBe(1)
  })

  it('字段是字符串数字（Tauri/HTTP 序列化差异）也不误判', () => {
    expect(engineContractState({ api_contract: '2' as unknown as number }).stale).toBe(false)
  })

  it('没有健康数据时不弹提示（引擎还没连上，谈不上旧版）', () => {
    expect(engineContractState(null).stale).toBe(false)
    expect(engineContractState(undefined).stale).toBe(false)
  })

  it('期望值本身是 2，改动这里必须同步引擎的 API_CONTRACT', () => {
    expect(REQUIRED_API_CONTRACT).toBe(2)
  })
})
