import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import ResultTable from '../ResultTable.vue'

const stubs = {
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading', 'stripe'],
    template: '<div class="rt-table-stub"><slot /><slot name="empty" /></div>',
  },
  'el-table-column': { props: ['prop', 'label'], template: '<col class="col-stub" />' },
}

function mountResult(props: Record<string, unknown> = {}) {
  return mount(ResultTable, { props: props as never, global: { stubs } })
}

describe('ResultTable 结果表', () => {
  it('将行列与加载态透传给底层 DataTable，并按列配置渲染列', () => {
    const rows = [{ name: 'A' }, { name: 'B' }]
    const wrapper = mountResult({ columns: ['name', 'price'], rows, loading: false })
    const table = wrapper.findComponent({ name: 'DataTable' })
    expect(table.props('data')).toEqual(rows)
    expect(table.props('loading')).toBe(false)
    expect(wrapper.findAll('.col-stub')).toHaveLength(2)
    wrapper.unmount()
  })

  it('未传 total 时不显示总行数', () => {
    const wrapper = mountResult({ rows: [{ a: 1 }] })
    expect(wrapper.find('.total-tip').exists()).toBe(false)
    wrapper.unmount()
  })

  it('传入 total 时显示总行数', () => {
    const wrapper = mountResult({ rows: [{ a: 1 }], total: 137 })
    expect(wrapper.find('.total-tip').text()).toBe('共 137 行')
    wrapper.unmount()
  })

  it('空态插槽提示透出到底层表格', () => {
    const wrapper = mountResult({ columns: ['a'], rows: [] })
    expect(wrapper.text()).toContain('无数据')
    wrapper.unmount()
  })
})
