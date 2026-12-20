/**
 * 自动化 AI 测试页：渠道 / Agent / Agent Team 选项读取失败显式提示并可重试。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'

const aiApi = vi.hoisted(() => ({
  getAiChannels: vi.fn(),
  getAgentPage: vi.fn(),
  getAgentTeamPage: vi.fn(),
  addPrompt: vi.fn(),
}))
const msg = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('@/api/modules/ai', () => aiApi)
vi.mock('element-plus', () => ({ ElMessage: msg }))
vi.mock('@/composables/useMarkdown', () => ({ useMarkdown: () => ({ renderMarkdown: (s: string) => s || '' }) }))
vi.mock('@/views/test/composables/useTestChat', () => ({
  testQuickPrompts: [],
  useTestChat: () => ({
    messages: ref([]), input: ref(''), loading: ref(false), sessionId: ref(null),
    msgListRef: ref(null), isStreaming: ref(false), mode: ref('dialog'),
    channelId: ref(undefined), agentId: ref(undefined), teamId: ref(undefined),
    resetSession: vi.fn(), sendQuickPrompt: vi.fn(), sendMessage: vi.fn(),
    stopStreaming: vi.fn(), retry: vi.fn(),
  }),
}))

import ChatPage from '../chat.vue'

const stubs = {
  AgentThoughtStream: true,
  TestTemplateSelector: true,
  'el-card': { template: '<section><slot name="header" /><slot /></section>' },
  'el-tag': { template: '<span><slot /></span>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-radio-group': { template: '<div><slot /></div>' },
  'el-radio-button': { template: '<span><slot /></span>' },
  'el-select': { template: '<div><slot /></div>' },
  'el-option': { props: ['label'], template: '<span class="option-stub">{{ label }}</span>' },
  'el-empty': true,
  'el-input': true,
  'el-dialog': { props: ['modelValue'], template: '<div v-if="modelValue"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
}

describe('自动化 AI 测试页选项加载错误态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    aiApi.getAiChannels.mockResolvedValue({ data: { data: [{ channelId: 1, displayName: '默认渠道' }] } })
    aiApi.getAgentPage.mockResolvedValue({ data: { data: { records: [{ agentId: 1, agentName: '测试助手' }] } } })
    aiApi.getAgentTeamPage.mockResolvedValue({ data: { data: { records: [{ teamId: 1, teamName: '测试团队' }] } } })
  })

  it('三类选项全部读取失败显式提示，重试后恢复', async () => {
    aiApi.getAiChannels.mockRejectedValueOnce(new Error('ch 500'))
    aiApi.getAgentPage.mockRejectedValueOnce(new Error('ag 500'))
    aiApi.getAgentTeamPage.mockRejectedValueOnce(new Error('tm 500'))
    const w = mount(ChatPage, { global: { stubs: stubs as never } })
    await flushPromises()
    expect(w.text()).toContain('选项读取失败')
    expect(w.text()).toContain('AI 渠道（ch 500）')
    expect(w.text()).toContain('Agent（ag 500）')
    expect(w.text()).toContain('Agent Team（tm 500）')

    await w.find('.options-error .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('选项读取失败')
    expect(aiApi.getAiChannels).toHaveBeenCalledTimes(2)
    expect(aiApi.getAgentPage).toHaveBeenCalledTimes(2)
    expect(aiApi.getAgentTeamPage).toHaveBeenCalledTimes(2)
    w.unmount()
  })

  it('部分选项失败时保留成功选项并仅提示失败项', async () => {
    aiApi.getAgentPage.mockRejectedValueOnce(new Error('ag 502'))
    const w = mount(ChatPage, { global: { stubs: stubs as never } })
    await flushPromises()
    expect(w.text()).toContain('选项读取失败：Agent（ag 502）')
    expect(w.text()).not.toContain('AI 渠道（')
    expect(w.text()).not.toContain('Agent Team（')
    expect(w.text()).toContain('默认渠道')
    w.unmount()
  })
})