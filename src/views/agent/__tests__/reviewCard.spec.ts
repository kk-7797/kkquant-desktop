/**
 * 复盘卡（W3-3）测试。锁四条产品规则：
 * 1. 数据没读到要显式报错，不能给一张"看起来正常"的空卡；
 * 2. 部分缺失要显示 status=partial 和具体缺了什么；
 * 3. 没有结算样本时胜率显示"—"，不能写 0%；
 * 4. "说过"和"真下单"是两个数字，不能合并展示。
 */
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import ReviewCard from '@/views/agent/components/ReviewCard.vue'

const DAILY = {
  date: '2026-11-10',
  generated_at: '2026-11-10T15:10:00',
  status: 'ok',
  errors: [],
  headline: '今天 3 条建议：确认 1、拒绝 1、待处理 1',
  counts: { proposed: 1, accepted: 1, rejected: 1, executed: 0, expired: 0, total: 3 },
  settled: 0,
  notes: ['尚无结算样本：T+5 结算未到，今天不判断对错'],
  rows: [],
  schedule: { at: '15:10', mode: 'on_demand', note: '本机按需计算，尚未接入定时任务' },
}

const WEEKLY = {
  week: { from: '2026-11-09', to: '2026-11-15' },
  generated_at: '2026-11-10T15:10:00',
  status: 'ok',
  errors: [],
  headline: '本周说过 5 条（买 4 / 卖 1），真下单 1 条；确认未下单 1 条',
  said: { total: 5, buy: 4, sell: 1, accepted: 2, rejected: 2, proposed: 1, expired: 0 },
  did: { ordered: 1, executed: 1, accepted_not_ordered: 1 },
  gaps: [{ key: 'accepted_not_ordered', label: '确认了但没下单', count: 1 }],
  rejects: {},
  settled: 1,
  win_rate: 100,
  avg_pnl_pct: 4,
  notes: [],
  rows: [],
}

describe('ReviewCard 复盘卡', () => {
  it('生成失败时把失败原因显示出来，而不是留一张空卡', () => {
    const w = mount(ReviewCard, {
      props: { daily: null, weekly: null, dailyError: '网络错误：连接被拒绝' },
    })
    expect(w.text()).toContain('复盘生成失败')
    expect(w.text()).toContain('连接被拒绝')
    expect(w.find('.rv-counts').exists()).toBe(false)
  })

  it('部分缺失时标 partial 并列出缺失项', () => {
    const w = mount(ReviewCard, {
      props: {
        daily: { ...DAILY, status: 'partial', errors: ['结算结果读取失败：db locked'] },
        weekly: WEEKLY,
      },
    })
    expect(w.text()).toContain('部分缺失')
    expect(w.text()).toContain('结算结果读取失败：db locked')
  })

  it('空的一天要解释为什么空', () => {
    const w = mount(ReviewCard, {
      props: {
        daily: { ...DAILY, headline: '今天 0 条建议', notes: ['今天没有产生建议。'] },
        weekly: WEEKLY,
      },
    })
    expect(w.text()).toContain('今天没有产生建议')
  })

  it('没有结算样本时胜率显示 —，不写 0%', () => {
    const w = mount(ReviewCard, {
      props: {
        daily: DAILY,
        weekly: { ...WEEKLY, settled: 0, win_rate: null, avg_pnl_pct: null },
      },
    })
    expect(w.text()).toContain('—')
    expect(w.text()).not.toContain('0%')
  })

  it('说过与真下单是两个独立数字，且周报生成失败会报错', () => {
    const ok = mount(ReviewCard, { props: { daily: DAILY, weekly: WEEKLY } })
    expect(ok.text()).toContain('说过')
    expect(ok.text()).toContain('真下单')
    expect(ok.text()).toContain('确认未下单 1')

    const failed = mount(ReviewCard, {
      props: { daily: DAILY, weekly: null, weeklyError: '接口 500' },
    })
    expect(failed.text()).toContain('周报生成失败')
    expect(failed.text()).toContain('接口 500')
  })
})
