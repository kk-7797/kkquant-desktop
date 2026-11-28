import { describe, expect, it } from 'vitest'
import {
  countExecutionEvents,
  eventDetailText,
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

describe('eventDetailText', () => {
  it('有方向且有数量：量价一起写出来', () => {
    expect(eventDetailText({ kind: 'order', side: '买', qty: 1700, price: 9.87 }))
      .toBe('买 1700 @ 9.87')
  })
  it('有方向没价格：只写方向与数量，不补 0', () => {
    expect(eventDetailText({ kind: 'signal', side: '卖', qty: 100, price: 0 }))
      .toBe('卖 100')
  })
  it('info 事件没有成交要素时退回 detail 里的人话，不再显示 0 @ 0', () => {
    const text = eventDetailText({
      kind: 'info',
      side: '',
      qty: 0,
      price: 0,
      detail: '{"event":"waiting_open","nextOpenAt":"2026-11-30T09:30","note":"等待开盘 09:30"}'
    })
    expect(text).toBe('等待开盘 09:30')
    expect(text).not.toContain('0 @ 0')
  })
  it('detail 只有 reason：用 reason 当文案', () => {
    expect(eventDetailText({ kind: 'error', detail: '{"reason":"FQGate 未响应"}' }))
      .toBe('FQGate 未响应')
  })
  it('只剩键值对时拼关键字段，别只显示破折号', () => {
    expect(eventDetailText({ kind: 'signal', detail: '{"signalDate":"2026-11-27","picked":3}' }))
      .toBe('signalDate=2026-11-27 · picked=3')
  })
  it('什么信息都没有才显示破折号', () => {
    expect(eventDetailText({ kind: 'info', qty: 0, price: 0, detail: '' })).toBe('—')
  })
})
