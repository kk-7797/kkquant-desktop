import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import RunRowActions from '../RunRowActions.vue'
import type { LocalRun } from '@/api/modules/local'

const stubs = {
  'el-button': {
    props: ['loading', 'type', 'plain'],
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

const runningRun = { id: 'r1', status: 'running' } as LocalRun
const stoppedRun = { id: 'r2', status: 'stopped' } as LocalRun

describe('RunRowActions 运行行操作列', () => {
  it('运行中：渲染详情/手动执行/停止，三个事件分别上抛', async () => {
    const wrapper = mount(RunRowActions, {
      props: { run: runningRun, busyId: '' },
      global: { stubs },
    })
    const labels = wrapper.findAll('.btn-stub').map((b) => b.text())
    expect(labels).toEqual(['详情', '手动执行', '停止'])

    await wrapper.findAll('.btn-stub')[0].trigger('click')
    expect(wrapper.emitted('detail')).toEqual([[runningRun]])
    await wrapper.findAll('.btn-stub')[1].trigger('click')
    expect(wrapper.emitted('tick')).toEqual([[runningRun]])
    await wrapper.findAll('.btn-stub')[2].trigger('click')
    expect(wrapper.emitted('stop')).toEqual([[runningRun]])
    expect(wrapper.emitted('delete')).toBeUndefined()
    wrapper.unmount()
  })

  it('非运行：渲染详情/删除，删除事件上抛', async () => {
    const wrapper = mount(RunRowActions, {
      props: { run: stoppedRun, busyId: '' },
      global: { stubs },
    })
    const labels = wrapper.findAll('.btn-stub').map((b) => b.text())
    expect(labels).toEqual(['详情', '删除'])

    await wrapper.findAll('.btn-stub')[1].trigger('click')
    expect(wrapper.emitted('delete')).toEqual([[stoppedRun]])
    expect(wrapper.emitted('tick')).toBeUndefined()
    expect(wrapper.emitted('stop')).toBeUndefined()
    wrapper.unmount()
  })
})
