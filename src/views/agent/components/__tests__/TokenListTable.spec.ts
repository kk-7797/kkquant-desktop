import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import TokenListTable from '../TokenListTable.vue'
import type { AgentTokenRow } from '@/api/modules/agent-token'

const stubs = {
  'el-table': {
    props: ['data'],
    template: '<div class="el-table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  'el-table-column': { props: ['label'], template: '<div class="col-stub" />' },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-button': {
    props: ['type', 'plain'],
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

const tokens: AgentTokenRow[] = [
  {
    tokenId: 1,
    name: '桌面客户端',
    tokenPrefix: 'kk-****1234',
    scopeNames: ['R', 'W'],
    tradeEnabled: false,
    active: true,
    expiresAt: '2027-03-20',
  },
]

describe('TokenListTable 接入令牌只读表', () => {
  it('令牌列表透传到表格（data-count 与入参一致）', () => {
    const wrapper = mount(TokenListTable, {
      props: { tokens },
      global: { stubs },
    })
    expect(wrapper.find('.el-table-stub').attributes('data-count')).toBe('1')
    wrapper.unmount()
  })

  it('空令牌列表渲染空表', () => {
    const wrapper = mount(TokenListTable, {
      props: { tokens: [] },
      global: { stubs },
    })
    expect(wrapper.find('.el-table-stub').attributes('data-count')).toBe('0')
    wrapper.unmount()
  })
})
