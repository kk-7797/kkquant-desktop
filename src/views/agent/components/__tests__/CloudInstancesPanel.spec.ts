import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import CloudInstancesPanel, { type CloudInstance } from '../CloudInstancesPanel.vue'

const instances: CloudInstance[] = [
  { instanceId: 'c1', strategyName: 'M-Board60', at: '2026-12-20 10:00:00' },
]

const stubs = {
  'el-button': {
    props: ['loading'],
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

describe('CloudInstancesPanel 云端实例只读面板', () => {
  it('渲染实例名/编号/提交时间，停止按钮上抛事件', async () => {
    const wrapper = mount(CloudInstancesPanel, {
      props: { instances, stoppingId: '' },
      global: { stubs },
    })
    const text = wrapper.text()
    expect(text).toContain('M-Board60')
    expect(text).toContain('实例 c1')
    expect(text).toContain('提交于 10:00')

    await wrapper.find('.btn-stub').trigger('click')
    expect(wrapper.emitted('stop')).toEqual([['c1']])
    wrapper.unmount()
  })

  it('无实例时不渲染面板', () => {
    const wrapper = mount(CloudInstancesPanel, {
      props: { instances: [], stoppingId: '' },
      global: { stubs },
    })
    expect(wrapper.find('.cloud-runs').exists()).toBe(false)
    wrapper.unmount()
  })
})
