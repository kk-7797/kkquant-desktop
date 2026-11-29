import { describe, it, expect } from 'vitest'
import {
  resolveLiveGate,
  trustProgressLines,
  trustProgressText,
  paperProgressText,
  strategyStatusText
} from '../live-gate'

describe('信任/模拟/实盘统一语义（B3）', () => {
  const lockedTrust = {
    current_level: 'L2',
    days_elapsed: 0,
    days_needed: 14,
    samples: 0,
    samples_needed: 20,
    win_rate: 0,
    // 引擎口径：与 /api/trust 一致，都是 0–100 的百分数（实测 win_rate_needed=55.0）
    win_rate_needed: 55,
    can_upgrade: false
  }
  const okTrust = { ...lockedTrust, can_upgrade: true, days_elapsed: 14, samples: 20 }
  const lockedPaper = { can_go_live: false, trading_days: 0, min_days: 20, blockers: ['模拟运行 0 天'] }
  const okPaper = { can_go_live: true, trading_days: 20, min_days: 20, blockers: [] }

  it('关锁开关不参与判定：两项门槛都没达标时始终显示未解锁', () => {
    const v = resolveLiveGate({ trust: lockedTrust, paperGate: lockedPaper })
    expect(v.state).toBe('locked')
    expect(v.label).toBe('未解锁')
    expect(v.locked).toBe(true)
    expect(v.detail + v.phaseNo).not.toContain('已解锁实盘')
  })

  it('只有信任达标、模拟未达标时仍为未解锁', () => {
    const v = resolveLiveGate({ trust: okTrust, paperGate: lockedPaper })
    expect(v.state).toBe('locked')
  })

  it('只有模拟达标、信任未达标时仍为未解锁', () => {
    const v = resolveLiveGate({ trust: lockedTrust, paperGate: okPaper })
    expect(v.state).toBe('locked')
  })

  it('两项都达标才可申请', () => {
    const v = resolveLiveGate({ trust: okTrust, paperGate: okPaper })
    expect(v.state).toBe('appliable')
    expect(v.label).toBe('可申请')
    expect(v.locked).toBe(false)
    expect(v.detail).toContain('二次确认')
  })

  it('已有实盘实例时为已开启', () => {
    const v = resolveLiveGate({ trust: okTrust, paperGate: okPaper, liveRunning: true })
    expect(v.state).toBe('open')
    expect(v.label).toBe('已开启')
  })

  it('进度文案带口径，不裸露英文', () => {
    const v = resolveLiveGate({ trust: null, paperGate: null })
    expect(v.trustProgress).toContain('运行时长')
    expect(v.paperProgress).toBe('—')
    // 标签已经是「模拟：」，值里不能再带「模拟」
    expect(v.paperProgress).not.toContain('模拟')
    expect(paperProgressText(okPaper)).toContain('已达标')
    expect(paperProgressText(okPaper)).not.toContain('undefined')
    expect(trustProgressText(lockedTrust)).toContain('目标')
  })

  it('信任门槛拆成三行，窄卡片不会把「判不了」劈成两行', () => {
    const l = trustProgressLines(lockedTrust)
    expect(l.days).toBe('运行时长 0 / 14 天')
    expect(l.samples).toBe('样本 0 / 20')
    expect(l.win).toBe('胜率 判不了 / 目标 55%')
    // 每行都短到能塞进 255px 的窄卡（11px 字号约 23 字/行）
    for (const s of [l.days, l.samples, l.win]) expect(s.length).toBeLessThanOrEqual(23)
  })

  it('拆行版在无数据时也不缺口径', () => {
    const l = trustProgressLines(null)
    expect(l.days).toBe('运行时长 —')
    expect(l.win).toBe('胜率 —')
    expect(resolveLiveGate({ trust: null, paperGate: null }).trustLines.win).toBe('胜率 —')
  })

  it('拼成一整句时与拆行版同源，不会各写一份', () => {
    const l = trustProgressLines(lockedTrust)
    expect(trustProgressText(lockedTrust)).toBe(`${l.days} · ${l.samples} · ${l.win}`)
  })

  it('一条结算样本都没有时胜率写「判不了」，不写 0%', () => {
    const line = trustProgressText(lockedTrust)
    expect(line).toContain('样本 0 / 20')
    expect(line).toContain('胜率 判不了')
    expect(line).not.toContain('0%')
  })

  it('有样本后照常给胜率百分数', () => {
    const line = trustProgressText({ ...lockedTrust, samples: 4, win_rate: 33.3 })
    expect(line).toContain('样本 4 / 20')
    expect(line).toContain('33.3%')
    expect(line).not.toContain('判不了')
  })

  it('模拟门槛不把「模拟运行 N 天」重复说一遍', () => {
    const line = paperProgressText({
      can_go_live: false,
      trading_days: 0,
      min_days: 20,
      blockers: ['模拟运行 0 天，需 ≥ 20 天']
    })
    expect(line).toBe('0 / 20 天')
    expect(line.match(/0 天/g)?.length).toBe(1)
    expect(line).not.toContain('模拟')
  })

  it('模拟门槛保留胜率这类额外原因（不因去掉重复句而丢信息）', () => {
    const line = paperProgressText({
      can_go_live: false,
      trading_days: 5,
      min_days: 20,
      blockers: ['模拟运行 5 天，需 ≥ 20 天', '回测胜率 30.0%，需 ≥ 55%']
    })
    expect(line).toContain('5 / 20 天')
    expect(line).toContain('回测胜率 30.0%，需 ≥ 55%')
    expect(line).not.toContain('模拟运行 5 天')
  })

  it('胜率门槛按百分数口径展示，不把 55% 放大成 5500%', () => {
    const line = trustProgressText(lockedTrust)
    expect(line).toContain('目标 55%')
    expect(line).not.toContain('5500')
  })
})

describe('策略状态中文化（B6）', () => {
  it('英文状态码翻译成产品说法', () => {
    expect(strategyStatusText('draft')).toBe('草稿（未发布）')
    expect(strategyStatusText('verified')).toBe('已发布')
    expect(strategyStatusText('stopped')).toBe('已停用')
    expect(strategyStatusText('simulating')).toBe('模拟运行中')
  })

  it('未知状态有中文兜底，不裸露英文', () => {
    expect(strategyStatusText(undefined)).toBe('未知状态')
    expect(strategyStatusText('weird')).toBe('未知状态')
  })
})
