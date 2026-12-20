import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import ChannelsHealthTable, { type ChannelVO } from '../ChannelsHealthTable.vue'

const stubs = {
  'el-table': {
    props: ['data'],
    template: '<div class="el-table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  'el-table-column': { props: ['label'], template: '<div class="col-stub" />' },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-button': {
    props: ['loading'],
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

const channels: ChannelVO[] = [
  {
    channelId: 'ch-1',
    channelName: 'guling',
    model: 'qwen-max',
    healthStatus: 'UP',
    hasApiKey: true,
    apiKeyMasked: 'sk-****1234',
    lastTest: { testedAt: '2026-12-20 10:00', message: 'OK', ok: true },
  },
]

describe('ChannelsHealthTable 渠道健康只读表', () => {
  it('渠道列表透传到表格（data-count 与入参一致）', () => {
    const wrapper = mount(ChannelsHealthTable, {
      props: { channels, testing: '' },
      global: { stubs },
    })
    expect(wrapper.find('.el-table-stub').attributes('data-count')).toBe('1')
    wrapper.unmount()
  })

  it('空渠道列表渲染空表', () => {
    const wrapper = mount(ChannelsHealthTable, {
      props: { channels: [], testing: '' },
      global: { stubs },
    })
    expect(wrapper.find('.el-table-stub').attributes('data-count')).toBe('0')
    wrapper.unmount()
  })
})
