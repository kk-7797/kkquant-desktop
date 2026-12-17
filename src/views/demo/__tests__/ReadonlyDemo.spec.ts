/**
 * 只读 Web 演示页的守卫测试。
 *
 * 重点不是样式，而是「只读」这条硬约束：
 * - 页面必须显式标注演示数据、非真实行情、不可下单；
 * - 页面上不能有下单 / 发布实盘 / 启动策略这类写入口；
 * - 源码不能 import 任何交易或发布 API；
 * - 样例数据本身结构合理、确定性强。
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import DemoPage from '../index.vue'
import {
  DEMO_DISCLAIMER,
  dualThresholds,
  equitySeries,
  performanceMetrics,
  riskGates,
  riskRules,
  tradeRecords
} from '../mockData'

const WRITE_API = /placeOrder|startStrategy|publishStrategy|from\s+['"]@\/api|from\s+['"]@\/stores/

describe('只读 Web 演示页', () => {
  it('渲染演示标注且只读：没有任何下单/发布入口，也不 import 写 API', async () => {
    const wrapper = mount(DemoPage)
    const text = wrapper.text()

    expect(text).toContain('演示数据')
    expect(text).toContain('非真实行情')
    expect(text).toContain('不可下单')
    expect(text).toContain(DEMO_DISCLAIMER)
    expect(text).toContain('样例净值曲线')
    expect(text).toContain('样例成交明细')

    // 切换区块用的原生按钮是唯一可点元素，且文案与交易无关
    const buttons = wrapper.findAll('button')
    expect(buttons.length).toBeGreaterThan(0)
    buttons.forEach((button) => {
      expect(button.text()).not.toMatch(/下单|发布实盘|开启实盘|启动策略|提交委托/)
    })
    expect(wrapper.findAll('input')).toHaveLength(0)

    // 风控区块只在切页后渲染，切换后同样保持只读
    await buttons[1].trigger('click')
    const riskText = wrapper.text()
    expect(riskText).toContain('样例风控面板')
    expect(riskText).toContain('双门槛判定（样例）')
    expect(riskText).toContain('样例风控规则')
    wrapper.findAll('button').forEach((button) => {
      expect(button.text()).not.toMatch(/下单|发布实盘|开启实盘|启动策略|提交委托/)
    })

    const pageSource = readFileSync(resolve(__dirname, '../index.vue'), 'utf-8')
    const dataSource = readFileSync(resolve(__dirname, '../mockData.ts'), 'utf-8')
    expect(pageSource).not.toMatch(WRITE_API)
    expect(dataSource).not.toMatch(WRITE_API)

    const routerSource = readFileSync(resolve(__dirname, '../../../router/index.ts'), 'utf-8')
    expect(routerSource).toContain("path: '/demo'")
    expect(routerSource).toContain("name: 'ReadonlyDemo'")
    expect(routerSource).toContain("meta: { title: '只读演示', noAuth: true")

    wrapper.unmount()
  })

  it('样例数据结构合理：日期严格递增、净值有效、绩效与风控字段齐全', () => {
    expect(equitySeries.length).toBeGreaterThan(10)
    // 单调性约束落在时间轴上；净值本身允许正常回撤
    for (let i = 1; i < equitySeries.length; i += 1) {
      expect(equitySeries[i].date > equitySeries[i - 1].date).toBe(true)
      expect(equitySeries[i].equity).toBeGreaterThan(0)
      expect(equitySeries[i].benchmark).toBeGreaterThan(0)
    }
    expect(equitySeries[0].equity).toBe(1)
    expect(equitySeries[equitySeries.length - 1].equity).toBeGreaterThan(equitySeries[0].equity)

    const labels = performanceMetrics.map((m) => m.label)
    expect(labels).toEqual(
      expect.arrayContaining(['累计收益', '年化收益', '最大回撤', '夏普比率', '胜率', '交易次数'])
    )
    expect(performanceMetrics.every((m) => m.value.length > 0 && m.hint.length > 0)).toBe(true)

    expect(tradeRecords.length).toBeGreaterThan(0)
    expect(tradeRecords.every((t) => t.action === '开仓' || t.action === '平仓')).toBe(true)
    expect(riskGates.length).toBeGreaterThan(0)
    expect(dualThresholds).toHaveLength(2)
    expect(dualThresholds.every((t) => t.lines.length >= 2 && t.note.length > 0)).toBe(true)
    expect(riskRules.length).toBeGreaterThan(0)
    expect(riskRules.every((r) => r.threshold.length > 0 && r.sampleResult.length > 0)).toBe(true)
  })
})
