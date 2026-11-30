import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import PaginationBar from '../PaginationBar.vue'

const stubs = {
  'el-pagination': {
    name: 'ElPagination',
    props: ['currentPage', 'pageSize', 'pageSizes', 'total', 'layout', 'background'],
    emits: ['size-change', 'current-change', 'update:currentPage', 'update:pageSize'],
    template: '<nav class="pagination-stub" />',
  },
}

function mountBar(props: Record<string, unknown>) {
  return mount(PaginationBar, { props: props as never, global: { stubs } })
}

describe('PaginationBar 分页条', () => {
  it('透传 total 与默认每页条数选项', () => {
    const wrapper = mountBar({ total: 137 })
    const stub = wrapper.findComponent({ name: 'ElPagination' })
    expect(stub.props('total')).toBe(137)
    expect(stub.props('pageSizes')).toEqual([10, 20, 50, 100])
    expect(stub.props('currentPage')).toBe(1)
    expect(stub.props('pageSize')).toBe(20)
    wrapper.unmount()
  })

  it('翻页触发 change 事件并携带当前每页条数', async () => {
    const wrapper = mountBar({ total: 137, currentPage: 2, pageSize: 20 })
    const stub = wrapper.findComponent({ name: 'ElPagination' })
    await stub.vm.$emit('current-change', 3)
    expect(wrapper.emitted('change')).toEqual([[3, 20]])
    wrapper.unmount()
  })

  it('改每页条数后重置到第一页，并回写 currentPage', async () => {
    const wrapper = mountBar({ total: 300, currentPage: 4, pageSize: 20 })
    const stub = wrapper.findComponent({ name: 'ElPagination' })
    await stub.vm.$emit('size-change', 50)
    expect(wrapper.emitted('change')).toEqual([[1, 50]])
    expect(wrapper.emitted('update:currentPage')).toEqual([[1]])
    wrapper.unmount()
  })

  it('外部传入的 currentPage/pageSize 同步到控件', () => {
    const wrapper = mountBar({ total: 80, currentPage: 5, pageSize: 50 })
    const stub = wrapper.findComponent({ name: 'ElPagination' })
    expect(stub.props('currentPage')).toBe(5)
    expect(stub.props('pageSize')).toBe(50)
    wrapper.unmount()
  })
})
