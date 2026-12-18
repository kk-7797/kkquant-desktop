import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import DataTable from '../DataTable.vue'

const stubs = {
  'el-card': { template: '<div class="card-stub"><slot /></div>' },
  'el-button': { props: ['loading', 'icon', 'circle', 'ariaLabel'], template: '<button class="btn-stub" :aria-label="ariaLabel"><slot /></button>' },
  'el-table': {
    name: 'ElTable',
    props: ['data', 'stripe', 'border', 'virtual', 'rowHeight'],
    emits: ['selection-change', 'sort-change'],
    template: '<table class="table-stub"><slot /></table>',
  },
  'el-table-column': { props: ['prop', 'align', 'className'], template: '<col class="col-stub" />' },
  DataTableSkeleton: { template: '<div class="skeleton-stub" />' },
  StateBlock: { props: ['type', 'title'], template: '<div class="state-stub">{{ title }}</div>' },
}

function mountTable(props: Record<string, unknown> = {}, slots?: Record<string, string>) {
  return mount(DataTable, { props: props as never, global: { stubs }, slots })
}

describe('DataTable 通用表格', () => {
  it('loading 时渲染骨架屏，不渲染真实表格', () => {
    const wrapper = mountTable({ data: [], loading: true })
    expect(wrapper.find('.skeleton-stub').exists()).toBe(true)
    expect(wrapper.find('.table-stub').exists()).toBe(false)
    wrapper.unmount()
  })

  it('非 loading 时渲染表格并透传数据', () => {
    const rows = [{ id: 1 }, { id: 2 }]
    const wrapper = mountTable({ data: rows })
    const table = wrapper.findComponent({ name: 'ElTable' })
    expect(table.props('data')).toEqual(rows)
    expect(wrapper.find('.skeleton-stub').exists()).toBe(false)
    wrapper.unmount()
  })

  it('无 toolbar 插槽时不显示刷新按钮', () => {
    const wrapper = mountTable({ data: [] })
    expect(wrapper.find('[aria-label="刷新表格数据"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('toolbar 插槽存在时显示刷新按钮，点击触发 refresh', async () => {
    const wrapper = mountTable({ data: [] }, { toolbar: '<span class="tool">筛选</span>' })
    expect(wrapper.find('.tool').text()).toBe('筛选')
    const btn = wrapper.find('[aria-label="刷新表格数据"]')
    expect(btn.exists()).toBe(true)
    await btn.trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(1)
    wrapper.unmount()
  })

  it('数据量超阈值自动启用虚拟滚动；显式开启也启用', () => {
    const many = mountTable({ data: Array.from({ length: 101 }, (_, i) => ({ id: i })) })
    expect(many.findComponent({ name: 'ElTable' }).props('virtual')).toBe(true)
    many.unmount()

    const forced = mountTable({ data: [{ id: 1 }], virtualScroll: true })
    expect(forced.findComponent({ name: 'ElTable' }).props('virtual')).toBe(true)
    forced.unmount()

    const few = mountTable({ data: [{ id: 1 }] })
    expect(few.findComponent({ name: 'ElTable' }).props('virtual')).toBe(false)
    few.unmount()
  })

  it('selection-change 与 sort-change 事件透传', async () => {
    const wrapper = mountTable({ data: [{ id: 1 }] })
    const table = wrapper.findComponent({ name: 'ElTable' })
    await table.vm.$emit('selection-change', [{ id: 1 }])
    expect(wrapper.emitted('selection-change')?.[0]?.[0]).toEqual([{ id: 1 }])
    await table.vm.$emit('sort-change', { column: null, prop: 'price', order: 'descending' })
    const sortEvent = wrapper.emitted('sort-change')
    expect(sortEvent?.[0]?.[0] ?? {}).toMatchObject({ prop: 'price', order: 'descending' })
    wrapper.unmount()
  })

  it('numericColumns 为逐页接入口径：基座不追加同名字段列', () => {
    const wrapper = mountTable({ data: [{ price: 1, qty: 2 }], numericColumns: ['price', 'qty'] })
    // 不再自动注入重复列：除页面默认槽外没有额外 col-stub
    expect(wrapper.findAll('.col-stub')).toHaveLength(0)
    wrapper.unmount()
  })

  it('compact 密度下行高取 36px', () => {
    const wrapper = mountTable({ data: [{ id: 1 }], density: 'compact' })
    expect(wrapper.findComponent({ name: 'ElTable' }).props('rowHeight')).toBe(36)
    expect(wrapper.classes()).toContain('data-table--compact')
    wrapper.unmount()
  })

  it('error 状态优先展示错误块', () => {
    const wrapper = mountTable({ data: [], error: '服务不可用' })
    expect(wrapper.find('.state-stub').text()).toBe('服务不可用')
    expect(wrapper.find('.table-stub').exists()).toBe(false)
    wrapper.unmount()
  })

  it('empty / batch-actions / summary / export 槽透传', () => {
    const wrapper = mountTable(
      { data: [] },
      {
        empty: '<div class="empty-slot">自定义空态</div>',
        'batch-actions': '<span class="batch">批量删除</span>',
        summary: '<span class="summary">合计 2 行</span>',
        export: '<span class="export">导出</span>',
      }
    )
    expect(wrapper.find('.empty-slot').text()).toBe('自定义空态')
    expect(wrapper.find('.batch').text()).toBe('批量删除')
    expect(wrapper.find('.summary').text()).toBe('合计 2 行')
    expect(wrapper.find('.export').text()).toBe('导出')
    wrapper.unmount()
  })
})
