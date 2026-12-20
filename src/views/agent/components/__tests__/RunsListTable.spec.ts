import { describe, expect, it } from 'vitest'
import { computed, defineComponent, h, inject, provide, type ComputedRef } from 'vue'
import { mount } from '@vue/test-utils'
import type { LocalRun } from '@/api/modules/local'
import RunsListTable from '../RunsListTable.vue'

const rowsKey = Symbol('rows')

const ElTableStub = defineComponent({
  props: { data: { type: Array, default: () => [] } },
  setup(props, { slots }) {
    provide(rowsKey, computed(() => props.data as unknown[]))
    return () =>
      h('div', { class: 'table-stub' }, props.data.length ? [slots.default?.()] : [slots.empty?.()])
  },
})

const ElTableColumnStub = defineComponent({
  props: { label: String },
  setup(props, { slots }) {
    const rows = inject<ComputedRef<unknown[]>>(rowsKey)
    return () =>
      h(
        'div',
        { class: 'col-stub', 'data-label': props.label },
        (rows?.value || []).map((row) => h('div', { class: 'cell-stub' }, slots.default?.({ row })))
      )
  },
})

const stubs = {
  'el-table': ElTableStub,
  'el-table-column': ElTableColumnStub,
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-button': {
    props: ['loading', 'type'],
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
  StateBlock: {
    props: ['title', 'description', 'actionText', 'type'],
    emits: ['action'],
    template:
      '<div class="state-stub" :data-type="type">{{ title }}|{{ description }}<button class="state-action" v-if="actionText" @click="$emit(\'action\')">{{ actionText }}</button></div>',
  },
}

const baseRun = {
  id: 'run-1',
  strategyId: 's1',
  strategyName: '双均线',
  mode: 'sim',
  status: 'running',
  channel: 'sim',
  symbols: ['600519'],
  capital: 100000,
  accountSlot: 0,
  lastError: '',
} as unknown as LocalRun

function mountTable(overrides: Record<string, unknown> = {}) {
  return mount(RunsListTable, {
    props: {
      runs: [],
      accounts: [],
      loading: false,
      lastError: '',
      busyId: '',
      ...overrides,
    } as never,
    global: { stubs },
  })
}

describe('RunsListTable 运行列表', () => {
  it('空列表按加载中 / 失败可重试 / 空态启动三态展示', async () => {
    const loading = mountTable({ loading: true })
    expect(loading.text()).toContain('正在读取运行实例…')
    expect(loading.find('.state-action').exists()).toBe(false)
    loading.unmount()

    const failed = mountTable({ lastError: '引擎 500' })
    expect(failed.text()).toContain('读取运行实例失败|引擎 500')
    await failed.find('.state-action').trigger('click')
    expect(failed.emitted('retry')).toEqual([[]])
    failed.unmount()

    const empty = mountTable()
    expect(empty.text()).toContain('还没有运行实例')
    await empty.find('.state-action').trigger('click')
    expect(empty.emitted('start')).toEqual([[]])
    empty.unmount()
  })

  it('有数据时渲染行字段与操作并透传行事件', async () => {
    const wrapper = mountTable({ runs: [baseRun], accounts: [] })
    expect(wrapper.text()).toContain('双均线')
    expect(wrapper.text()).toContain('模拟')
    expect(wrapper.text()).toContain('600519')
    expect(wrapper.text()).toContain('运行中')
    expect(wrapper.text()).toContain('实盘通道只支持 KKTrade 本机交易网关')

    const buttons = wrapper.findAll('.btn-stub')
    await buttons.find((b) => b.text() === '详情')!.trigger('click')
    expect(wrapper.emitted('detail')?.[0]?.[0]).toMatchObject({ id: 'run-1' })
    await buttons.find((b) => b.text() === '手动执行')!.trigger('click')
    expect(wrapper.emitted('tick')?.[0]?.[0]).toMatchObject({ id: 'run-1' })
    await buttons.find((b) => b.text() === '停止')!.trigger('click')
    expect(wrapper.emitted('stop')?.[0]?.[0]).toMatchObject({ id: 'run-1' })
    wrapper.unmount()
  })

  it('异常状态的运行显示错误原因并透传删除事件', async () => {
    const errRun = { ...baseRun, status: 'error', lastError: '通道断开' } as unknown as LocalRun
    const wrapper = mountTable({ runs: [errRun], busyId: 'run-1' })
    expect(wrapper.text()).toContain('通道断开')
    const del = wrapper.findAll('.btn-stub').find((b) => b.text() === '删除')
    await del!.trigger('click')
    expect(wrapper.emitted('delete')?.[0]?.[0]).toMatchObject({ id: 'run-1' })
    wrapper.unmount()
  })
})