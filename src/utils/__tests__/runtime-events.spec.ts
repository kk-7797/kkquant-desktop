import { describe, expect, it } from 'vitest'
import {
  countExecutionEvents,
  isExecutionEvent,
  parseEventDetail
} from '../runtime-events'

describe('parseEventDetail', () => {
  it('解析 JSON 文本 detail', () => {
    expect(parseEventDetail('{"execution":"filled"}')).toEqual({ execution: 'filled' })
  })
  it('对象 detail 原样返回', () => {
    expect(parseEventDetail({ execution: 'submitted' })).toEqual({ execution: 'submitted' })
  })
  it('坏 JSON / 空值退化为空对象', () => {
    expect(parseEventDetail('{bad')).toEqual({})
    expect(parseEventDetail(null)).toEqual({})
    expect(parseEventDetail('')).toEqual({})
  })
})

describe('isExecutionEvent', () => {
  it('signal + execution=filled 计为成交', () => {
    expect(isExecutionEvent({
      kind: 'signal',
      detail: '{"execution":"filled","qty":1700}'
    })).toBe(true)
  })
  it('signal + execution=submitted 计为委托', () => {
    expect(isExecutionEvent({
      kind: 'signal',
      detail: '{"execution":"submitted"}'
    })).toBe(true)
  })
  it('signal 无 execution 不算成交', () => {
    expect(isExecutionEvent({ kind: 'signal', detail: '{"signalDate":"2026-11-27"}' })).toBe(false)
  })
  it('kind=order 仍算成交（兼容未来补发 order 事件）', () => {
    expect(isExecutionEvent({ kind: 'order' })).toBe(true)
  })
  it('error / info 不算成交', () => {
    expect(isExecutionEvent({ kind: 'error', detail: '{"reason":"x"}' })).toBe(false)
    expect(isExecutionEvent({ kind: 'info' })).toBe(false)
  })
})

describe('countExecutionEvents', () => {
  it('混合事件流只数真实成交', () => {
    const events = [
      { kind: 'signal', detail: '{"execution":"filled"}' },
      { kind: 'signal', detail: '{"signalDate":"2026-11-27"}' },
      { kind: 'signal', detail: '{"execution":"submitted"}' },
      { kind: 'error', detail: '{"reason":"行情不可用"}' },
      { kind: 'info', detail: '{"event":"auto_universe"}' }
    ]
    expect(countExecutionEvents(events)).toBe(2)
  })
})
