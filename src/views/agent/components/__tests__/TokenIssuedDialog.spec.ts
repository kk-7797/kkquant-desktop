import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import TokenIssuedDialog from '../TokenIssuedDialog.vue'
import type { CreatedAgentToken } from '@/api/modules/agent-token'

const token = {
  tokenId: 1,
  token: 'abc-123-secret',
  expiresAt: '2026-12-21 00:00:00',
} as CreatedAgentToken

const stubs = {
  'el-dialog': {
    name: 'ElDialog',
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<div class="dlg-stub"><slot /></div>',
  },
  'el-input': {
    props: ['modelValue'],
    template: '<div class="inp-stub">{{ modelValue }}<slot /><slot name="append" /></div>',
  },
  'el-button': {
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

describe('TokenIssuedDialog 令牌签发回显对话框', () => {
  it('透传开关并回显明文与到期时间', () => {
    const wrapper = mount(TokenIssuedDialog, {
      props: { open: true, token },
      global: { stubs },
    })
    expect(wrapper.findComponent({ name: 'ElDialog' }).props('modelValue')).toBe(true)
    expect(wrapper.text()).toContain('abc-123-secret')
    expect(wrapper.text()).toContain('2026-12-21 00:00:00')
    wrapper.unmount()
  })

  it('关闭对话框时把 update:modelValue 转成 update:open 上抛', () => {
    const wrapper = mount(TokenIssuedDialog, {
      props: { open: true, token },
      global: { stubs },
    })
    wrapper.findComponent({ name: 'ElDialog' }).vm.$emit('update:modelValue', false)
    expect(wrapper.emitted('update:open')?.[0]).toEqual([false])
    wrapper.unmount()
  })

  it('点复制调用剪贴板写入明文', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText },
      configurable: true,
    })
    const wrapper = mount(TokenIssuedDialog, {
      props: { open: true, token },
      global: { stubs },
    })
    await wrapper.find('.btn-stub').trigger('click')
    expect(writeText).toHaveBeenCalledWith('abc-123-secret')
    wrapper.unmount()
  })
})
