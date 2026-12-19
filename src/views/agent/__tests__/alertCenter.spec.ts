/**
 * 告警中心（W4-1）测试。锁四条：
 * 1. 三档可辨：P0 一眼看出来，P2 只进简报、不占主列表；
 * 2. 确认后行上要显示"已确认"时间，不是简单消失；
 * 3. 读取失败要报错，不能显示"还没有任何告警记录"；
 * 4. 桌面通知被拒时必须当面说明（P0 只在本页可见）。
 */
import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const listLocalAlerts = vi.fn()
const ackLocalAlert = vi.fn()
const ackAllLocalAlerts = vi.fn()
const getLocalAlertWhy = vi.fn()
const notifyDesktop = vi.fn()

vi.mock('@/api/modules/local', () => ({
  LocalApiError: class LocalApiError extends Error {},
  listLocalAlerts: (...a: unknown[]) => listLocalAlerts(...a),
  ackLocalAlert: (...a: unknown[]) => ackLocalAlert(...a),
  ackAllLocalAlerts: (...a: unknown[]) => ackAllLocalAlerts(...a),
  getLocalAlertWhy: (...a: unknown[]) => getLocalAlertWhy(...a),
}))

vi.mock('element-plus', () => ({
  ElMessage: { success: vi.fn(), error: vi.fn(), info: vi.fn() },
  ElMessageBox: { confirm: vi.fn().mockResolvedValue('confirm') },
}))

vi.mock('@/utils/desktop-notify', () => ({
  notifyDesktop: (...a: unknown[]) => notifyDesktop(...a),
}))

import AlertCenter from '@/views/agent/AlertCenter.vue'

function alert(overrides: Record<string, unknown> = {}) {
  return {
    id: 'al-1',
    rule_id: 'rule-0001',
    symbol: '600519',
    level: 'P0',
    triggered_at: '2026-11-10T10:02:00',
    trigger_value: 'price=1700,stop=1710',
    message: '600519 触及止损位 1710（现价 1700）',
    delivered_channels: 'desk',
    ack_at: null,
    ...overrides,
  }
}

beforeEach(async () => {
  vi.clearAllMocks()
  notifyDesktop.mockResolvedValue('sent')
  listLocalAlerts.mockResolvedValue({ count: 0, items: [] })
  ackLocalAlert.mockResolvedValue({ acked: true })
  ackAllLocalAlerts.mockResolvedValue({ acked: 2 })
  vi.mocked((await import('element-plus')).ElMessageBox.confirm).mockResolvedValue('confirm' as never)
})

describe('AlertCenter 告警中心', () => {
  it('三档计数分开，P2 进简报而不占主列表', async () => {
    listLocalAlerts.mockResolvedValue({
      count: 3,
      items: [
        alert(),
        alert({ id: 'al-2', level: 'P1', message: '600519 跌幅 4.2% 超过阈值 3%' }),
        alert({ id: 'al-3', level: 'P2', message: '600036 占总资产 31% 超过 30%' }),
      ],
    })
    const w = mount(AlertCenter)
    await flushPromises()

    expect(w.text()).toContain('P0 需打断')
    expect(w.text()).toContain('P2 简报')
    // P2 出现在简报行里，但不在主列表行中
    expect(w.find('.ac-digest').text()).toContain('600036')
    const rowMessages = w.findAll('.ac-row .ac-msg').map((n) => n.text())
    expect(rowMessages.some((m) => m.includes('600036'))).toBe(false)
  })

  it('P0 行有独立样式标记，确认后从未确认队列移除', async () => {
    listLocalAlerts.mockResolvedValue({ count: 1, items: [alert()] })
    const w = mount(AlertCenter)
    await flushPromises()

    expect(w.find('.ac-row').classes()).toContain('lv-p0')
    expect(w.text()).toContain('1 个事件未确认')
    await w.find('.ac-ack').trigger('click')
    await flushPromises()

    expect(ackLocalAlert).toHaveBeenCalledWith('al-1')
    // 默认"只看未确认"，确认后这一行离开队列（记录仍留档，取消勾选可见）
    expect(w.findAll('.ac-row')).toHaveLength(0)
    expect(w.text()).toContain('0 个事件未确认')

    await w.find('.ac-acked input').setValue(false)
    expect(w.find('.ac-acked-tag').exists()).toBe(true)
  })

  it('一键归档把未确认全部标记已确认，记录仍留档', async () => {
    listLocalAlerts.mockResolvedValue({
      count: 2,
      items: [alert(), alert({ id: 'al-2', level: 'P1', message: '跌幅超阈值' })],
    })
    const w = mount(AlertCenter)
    await flushPromises()

    expect(w.find('.ac-bulk-ack').text()).toContain('归档 2 个未确认')
    await w.find('.ac-bulk-ack').trigger('click')
    await flushPromises()

    expect(ackAllLocalAlerts).toHaveBeenCalled()
    expect(listLocalAlerts).toHaveBeenCalledTimes(2) // 归档后重新拉一次
  })

  it('读取失败时显式报错，不显示"还没有任何告警记录"', async () => {
    listLocalAlerts.mockRejectedValue(new Error('本地引擎不可用 (500)'))
    const w = mount(AlertCenter)
    await flushPromises()
    expect(w.text()).toContain('读取告警失败')
    expect(w.text()).toContain('本地引擎不可用')
    expect(w.text()).not.toContain('还没有任何告警记录')
  })

  it('读取失败可点重试恢复，不必刷新整页', async () => {
    listLocalAlerts
      .mockRejectedValueOnce(new Error('本地引擎不可用 (500)'))
      .mockResolvedValueOnce({ count: 1, items: [alert()] })
    const w = mount(AlertCenter)
    await flushPromises()
    expect(w.find('.ac-error').text()).toContain('读取告警失败')

    await w.find('.ac-retry').trigger('click')
    await flushPromises()
    expect(w.find('.ac-error').exists()).toBe(false)
    expect(w.findAll('.ac-row')).toHaveLength(1)
  })

  it('勾选只看未确认时隐藏已确认的行', async () => {
    listLocalAlerts.mockResolvedValue({
      count: 2,
      items: [alert(), alert({ id: 'al-2', ack_at: '2026-11-10T10:05:00' })],
    })
    const w = mount(AlertCenter)
    await flushPromises()
    // 默认就是只看未确认 → 1 行
    expect(w.findAll('.ac-row')).toHaveLength(1)

    await w.find('.ac-acked input').setValue(false)
    expect(w.findAll('.ac-row')).toHaveLength(2)
    await w.find('.ac-acked input').setValue(true)
    expect(w.findAll('.ac-row')).toHaveLength(1)
  })

  it('桌面通知被拒时说清楚 P0 只在本页可见', async () => {
    notifyDesktop.mockResolvedValue('denied')
    const w = mount(AlertCenter)
    await flushPromises()
    expect(w.text()).toContain('桌面通知被系统拒绝')
    expect(w.text()).toContain('不会弹桌面通知')
  })

  it('"为什么推给我"展开后给出规则/判级/限频，规则已删要说明阈值无法追溯', async () => {
    listLocalAlerts.mockResolvedValue({ count: 1, items: [alert()] })
    getLocalAlertWhy.mockResolvedValue({
      alert_id: 'al-1',
      rule_id: 'rule-stop-600519',
      rule_type: 'stop_loss_hit',
      rule_label: '止损被击穿',
      rule_exists: false,
      level: 'P0',
      level_reason: '止损位已经被击穿，这是已经发生的亏损，晚一步处理代价直接',
      condition: '规则 rule-stop-600519 现在已经不存在（可能被删掉了），只能还原当时的触发值，阈值已无法追溯',
      values: [{ key: 'price', label: '现价', value: '1700' }],
      throttle: { cooldown_secs: 1800, daily_limit: 0, pushed_today: 0, suppressed_today: 0, cooldown_remaining_secs: 0 },
      channels: ['desk'],
      is_digest: false,
      summary: '这条是 P0 需打断：止损位已经被击穿…',
      trace: [{ step: '规则命中', detail: '止损被击穿在巡检时命中' }],
    })
    const w = mount(AlertCenter)
    await flushPromises()

    await w.find('.ac-why-btn').trigger('click')
    await flushPromises()

    expect(getLocalAlertWhy).toHaveBeenCalledWith('al-1')
    expect(w.find('.ac-why').text()).toContain('止损位已经被击穿')
    expect(w.find('.ac-why').text()).toContain('阈值无法追溯')
    expect(w.find('.ac-why').text()).toContain('现价 1700')
  })

  it('解释拿不到时直说，不编一个原因出来', async () => {
    listLocalAlerts.mockResolvedValue({ count: 1, items: [alert()] })
    getLocalAlertWhy.mockRejectedValue(new Error('本地引擎不可用 (500)'))
    const w = mount(AlertCenter)
    await flushPromises()

    await w.find('.ac-why-btn').trigger('click')
    await flushPromises()

    expect(w.find('.ac-why-error').text()).toContain('解释拿不到')
    expect(w.find('.ac-why-error').text()).toContain('本地引擎不可用')
    // 没有解释就不能出现"这条是 P0…"这类结论
    expect(w.find('.ac-why').text()).not.toContain('这条是')
  })
})
