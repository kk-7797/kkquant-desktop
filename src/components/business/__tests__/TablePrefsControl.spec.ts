import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import TablePrefsControl from '../TablePrefsControl.vue'

const columns = [
  { key: 'code', label: '编码' },
  { key: 'createTime', label: '创建时间' },
]

describe('TablePrefsControl', () => {
  it('取消勾选列时发出 toggle 事件', async () => {
    const w = mount(TablePrefsControl, { props: { columns, hidden: [], density: 'comfortable' } })
    const boxes = w.findAll('input[type="checkbox"]')
    expect((boxes[0].element as HTMLInputElement).checked).toBe(true)
    await boxes[0].trigger('change')
    expect(w.emitted('toggle')?.[0]).toEqual(['code'])
  })

  it('隐藏列对应复选框为未勾选，点击后发出 toggle', async () => {
    const w = mount(TablePrefsControl, { props: { columns, hidden: ['code'], density: 'comfortable' } })
    const boxes = w.findAll('input[type="checkbox"]')
    expect((boxes[0].element as HTMLInputElement).checked).toBe(false)
    await boxes[0].trigger('change')
    expect(w.emitted('toggle')?.[0]).toEqual(['code'])
  })

  it('切换密度与点击恢复默认分别发出事件', async () => {
    const w = mount(TablePrefsControl, { props: { columns, hidden: [], density: 'comfortable' } })
    await w.find('select').setValue('compact')
    expect(w.emitted('update:density')?.[0]).toEqual(['compact'])
    await w.find('.table-prefs__reset').trigger('click')
    expect(w.emitted('reset')).toHaveLength(1)
  })
})