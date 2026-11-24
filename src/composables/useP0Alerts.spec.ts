/**
 * P0 告警轮询（W4-1）测试。锁三条：
 * 1. 只有 P0 发桌面通知——P1/P2 不弹；
 * 2. 同一条 alert_id 只通知一次（巡检每 30s 重复写库，不记 id 就是骚扰）；
 * 3. 通知被拒 / 读取失败都要把状态亮出来。
 */
import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'

vi.mock('@/api/modules/local', () => ({
  LocalApiError: class LocalApiError extends Error {},
  listLocalAlerts: vi.fn(),
  ackLocalAlert: vi.fn(),
  ackLocalAlertGroup: vi.fn(),
}))

import { useP0Alerts } from '@/composables/useP0Alerts'
import { ackLocalAlert, ackLocalAlertGroup } from '@/api/modules/local'

function alert(id: string, level: string) {
  return {
    id,
    rule_id: 'rule-1',
    symbol: '600519',
    level,
    triggered_at: '2026-11-10T10:02:00',
    trigger_value: '',
    message: `${level} 测试告警`,
    delivered_channels: '',
    ack_at: null,
  }
}

function harness(options: Parameters<typeof useP0Alerts>[0]) {
  let api: ReturnType<typeof useP0Alerts> | null = null
  const Host = defineComponent({
    setup() {
      api = useP0Alerts(options)
      return () => h('div')
    },
  })
  const w = mount(Host)
  return { w, get api() { return api! } }
}

beforeEach(() => {
  localStorage.clear()
})

describe('useP0Alerts', () => {
  it('只对 P0 发通知，且同一条只通知一次', async () => {
    const notify = vi.fn().mockResolvedValue('sent')
    const fetchP0 = vi.fn().mockResolvedValue([alert('a1', 'P0')])
    const { api } = harness({ fetchP0, notify })
    await flushPromises()

    expect(fetchP0).toHaveBeenCalled()
    expect(notify).toHaveBeenCalledTimes(1)
    expect(api.alerts.value.map((a) => a.id)).toEqual(['a1'])

    await api.refresh()
    expect(notify).toHaveBeenCalledTimes(1)  // 第二次轮询不重复弹
  })

  it('通知权限被拒时记录 denied 状态，不静默', async () => {
    const notify = vi.fn().mockResolvedValue('denied')
    const { api } = harness({
      fetchP0: async () => [alert('a2', 'P0')],
      notify,
    })
    await flushPromises()
    expect(api.notifyState.value).toBe('denied')
  })

  it('折叠事件确认时按整组归档，不只 ack 最新一条', async () => {
    const notify = vi.fn().mockResolvedValue('sent')
    const folded = {
      ...alert('a9', 'P0'),
      repeat_count: 3,
      first_triggered_at: '2026-11-13T13:49:19',
      latest_triggered_at: '2026-11-24T13:24:44',
    }
    const { api } = harness({ fetchP0: async () => [folded], notify })
    await flushPromises()

    vi.mocked(ackLocalAlert).mockClear()
    vi.mocked(ackLocalAlertGroup).mockClear().mockResolvedValue({ acked: 3 })
    await api.ack(folded as never)

    expect(ackLocalAlertGroup).toHaveBeenCalledWith({
      rule_id: 'rule-1', symbol: '600519', level: 'P0',
    })
    expect(ackLocalAlert).not.toHaveBeenCalled()
    expect(api.alerts.value).toHaveLength(0)
  })

  it('单条告警仍然只 ack 自己那一条', async () => {
    const notify = vi.fn().mockResolvedValue('sent')
    const single = alert('a10', 'P0')
    const { api } = harness({ fetchP0: async () => [single], notify })
    await flushPromises()

    vi.mocked(ackLocalAlert).mockClear().mockResolvedValue({ acked: true })
    vi.mocked(ackLocalAlertGroup).mockClear()
    await api.ack(single as never)

    expect(ackLocalAlert).toHaveBeenCalledWith('a10')
    expect(ackLocalAlertGroup).not.toHaveBeenCalled()
  })

  it('读取失败要报错，且列表清空而不是留旧数据', async () => {
    const notify = vi.fn().mockResolvedValue('sent')
    const fetchP0 = vi.fn()
      .mockResolvedValueOnce([alert('a3', 'P0')])
      .mockRejectedValueOnce(new Error('引擎未连接'))
    const { api } = harness({ fetchP0, notify })
    await flushPromises()
    expect(api.alerts.value).toHaveLength(1)

    await api.refresh()
    expect(api.alerts.value).toHaveLength(0)
    expect(api.error.value).toContain('引擎未连接')
  })
})
