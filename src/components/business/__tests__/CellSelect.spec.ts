import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const local = vi.hoisted(() => ({ listLocalStrategies: vi.fn() }))
const sim = vi.hoisted(() => ({ listInstances: vi.fn() }))
vi.mock('@/api/modules/local', () => ({ listLocalStrategies: local.listLocalStrategies }))
vi.mock('@/api/modules/quant-sim-trading', () => ({ listInstances: sim.listInstances }))

import StatusTag from '../StatusTag.vue'
import PnlText from '../PnlText.vue'
import NumberCell from '../NumberCell.vue'
import TickerCell from '../TickerCell.vue'
import TickerSelect from '../TickerSelect.vue'
import StrategySelect from '../StrategySelect.vue'
import InstanceSelect from '../InstanceSelect.vue'

const stubs = {
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-select': {
    name: 'ElSelect',
    props: ['modelValue', 'disabled', 'placeholder', 'filterable', 'clearable', 'loading'],
    emits: ['change', 'update:modelValue'],
    template: '<div class="select-stub"><slot /></div>',
  },
  'el-option': {
    name: 'ElOption',
    props: ['label', 'value'],
    template: '<span class="option-stub"><slot /></span>',
  },
  'el-button': {
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

describe('StatusTag 状态标签', () => {
  it('已知状态映射人话文案与色阶', () => {
    const w = mount(StatusTag, { props: { status: 'simulating' }, global: { stubs } })
    expect(w.find('.tag-stub').text()).toBe('模拟中')
    w.unmount()
  })

  it('未知状态回退原始状态词，text 覆盖优先', () => {
    const w = mount(StatusTag, { props: { status: 'weird' }, global: { stubs } })
    expect(w.find('.tag-stub').text()).toBe('weird')
    w.unmount()

    const w2 = mount(StatusTag, { props: { status: 'live', text: '实盘中' }, global: { stubs } })
    expect(w2.find('.tag-stub').text()).toBe('实盘中')
    w2.unmount()
  })
})

describe('PnlText 盈亏数值', () => {
  it('正收益红色带加号，负收益绿色带减号', () => {
    const up = mount(PnlText, { props: { value: 12.34, mode: 'amount' }, global: { stubs } })
    expect(up.classes()).toContain('pnl-text--up')
    expect(up.text()).toContain('+')
    expect(up.text()).toContain('12.34')
    up.unmount()

    const down = mount(PnlText, { props: { value: -5.6 }, global: { stubs } })
    expect(down.classes()).toContain('pnl-text--down')
    expect(down.text()).toContain('−')
    down.unmount()
  })

  it('0 走中性，缺值显示占位语', () => {
    const zero = mount(PnlText, { props: { value: 0 }, global: { stubs } })
    expect(zero.classes()).toContain('pnl-text--neutral')
    zero.unmount()

    const missing = mount(PnlText, { props: { value: null }, global: { stubs } })
    expect(missing.find('.ph').exists()).toBe(true)
    missing.unmount()
  })

  it('rate 模式默认带 % 后缀', () => {
    const w = mount(PnlText, { props: { value: 0.123, mode: 'rate', decimals: 1 }, global: { stubs } })
    expect(w.text()).toContain('%')
    w.unmount()
  })
})

describe('NumberCell 数值单元格', () => {
  it('按小数位格式化并右对齐', () => {
    const w = mount(NumberCell, { props: { value: 1234.567, decimals: 2 }, global: { stubs } })
    expect(w.find('.number-cell__num').text()).toBe('1234.57')
    expect(w.classes()).toContain('number-cell--right')
    w.unmount()
  })

  it('缺值走占位语，formatter 优先', () => {
    const missing = mount(NumberCell, { props: { value: null }, global: { stubs } })
    expect(missing.find('.ph').exists()).toBe(true)
    missing.unmount()

    const fmt = mount(NumberCell, {
      props: { value: 1000, formatter: (v) => `${Number(v).toLocaleString()}` },
      global: { stubs },
    })
    expect(fmt.find('.number-cell__num').text()).toBe('1,000')
    fmt.unmount()
  })
})

describe('TickerCell 标的单元格', () => {
  it('代码/名称/市场标签依次渲染', () => {
    const w = mount(TickerCell, { props: { code: '600519', name: '贵州茅台', market: 'SH' }, global: { stubs } })
    expect(w.find('.ticker-cell__code').text()).toBe('600519')
    expect(w.find('.ticker-cell__name').text()).toBe('贵州茅台')
    expect(w.find('.tag-stub').text()).toBe('SH')
    w.unmount()
  })

  it('缺代码走占位语', () => {
    const w = mount(TickerCell, { props: { code: null }, global: { stubs } })
    expect(w.find('.ph').exists()).toBe(true)
    w.unmount()
  })
})

describe('TickerSelect 标的选择器', () => {
  const options = [
    { value: '600519', label: '600519', name: '贵州茅台', market: 'SH' },
    { value: '000001', label: '000001', name: '平安银行', market: 'SZ' },
  ]

  it('渲染选项并在选中时抛出对应选项', async () => {
    const w = mount(TickerSelect, { props: { options }, global: { stubs } })
    await flushPromises()
    expect(w.findAll('.option-stub')).toHaveLength(2)
    const select = w.findComponent({ name: 'ElSelect' })
    await select.vm.$emit('change', '000001')
    expect(w.emitted('update:modelValue')).toEqual([['000001']])
    expect((w.emitted('change')?.[0]?.[0] as any)?.value).toBe('000001')
    w.unmount()
  })
})

describe('StrategySelect 策略选择器', () => {
  beforeEach(() => {
    local.listLocalStrategies.mockReset()
  })

  it('挂载拉取策略并渲染名称 + 状态', async () => {
    local.listLocalStrategies.mockResolvedValue({
      items: [
        { id: 's1', name: '双均线交叉', status: 'verified' },
        { id: 's2', name: 'RSI 反转', status: 'draft' },
      ],
    })
    const w = mount(StrategySelect, { global: { stubs } })
    await flushPromises()
    expect(w.findAll('.option-stub')).toHaveLength(2)
    expect(w.text()).toContain('双均线交叉')
    w.unmount()
  })

  it('选中抛出策略行；接口失败留空', async () => {
    local.listLocalStrategies.mockResolvedValue({ items: [{ id: 's1', name: '双均线', status: 'draft' }] })
    const w = mount(StrategySelect, { global: { stubs } })
    await flushPromises()
    const select = w.findComponent({ name: 'ElSelect' })
    await select.vm.$emit('change', 's1')
    expect((w.emitted('change')?.[0]?.[0] as any)?.id).toBe('s1')
    w.unmount()

    local.listLocalStrategies
      .mockRejectedValueOnce(new Error('net'))
      .mockResolvedValueOnce({ items: [{ id: 's1', name: '双均线', status: 'draft' }] })
    const w2 = mount(StrategySelect, { global: { stubs } })
    await flushPromises()
    expect(w2.findAll('.option-stub')).toHaveLength(0)
    expect(w2.text()).toContain('策略列表加载失败：net')
    await w2.find('.select-load-error .btn-stub').trigger('click')
    await flushPromises()
    expect(w2.text()).not.toContain('策略列表加载失败')
    expect(w2.findAll('.option-stub')).toHaveLength(1)
    w2.unmount()
  })
})

describe('InstanceSelect 实例选择器', () => {
  beforeEach(() => {
    sim.listInstances.mockReset()
  })

  it('归一化 records 列表并渲染实例号 + 状态', async () => {
    sim.listInstances.mockResolvedValue({ data: { records: [{ instanceId: 'inst-1', id: 1, status: 'RUNNING' }] } })
    const w = mount(InstanceSelect, { global: { stubs } })
    await flushPromises()
    expect(w.findAll('.option-stub')).toHaveLength(1)
    expect(w.text()).toContain('inst-1')
    w.unmount()
  })

  it('选中抛出实例行；接口失败留空', async () => {
    sim.listInstances.mockResolvedValue({ records: [{ instanceId: 'inst-2', id: 2, status: 'STOPPED' }] })
    const w = mount(InstanceSelect, { global: { stubs } })
    await flushPromises()
    const select = w.findComponent({ name: 'ElSelect' })
    await select.vm.$emit('change', 'inst-2')
    expect((w.emitted('change')?.[0]?.[0] as any)?.instanceId).toBe('inst-2')
    w.unmount()

    sim.listInstances
      .mockRejectedValueOnce(new Error('net'))
      .mockResolvedValueOnce({ records: [{ instanceId: 'inst-2', id: 2, status: 'STOPPED' }] })
    const w2 = mount(InstanceSelect, { global: { stubs } })
    await flushPromises()
    expect(w2.findAll('.option-stub')).toHaveLength(0)
    expect(w2.text()).toContain('实例列表加载失败：net')
    await w2.find('.select-load-error .btn-stub').trigger('click')
    await flushPromises()
    expect(w2.text()).not.toContain('实例列表加载失败')
    expect(w2.findAll('.option-stub')).toHaveLength(1)
    w2.unmount()
  })
})
