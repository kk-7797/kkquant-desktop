import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'

vi.mock('@/composables/useAgentChat', () => ({
  useAgentChat: () => ({
    input: ref(''),
    msgListRef: ref(null),
    canSend: ref(false),
    messages: ref([]),
    loading: ref(false),
    sessionId: ref(''),
    quickPrompts: ref([]),
    sendMessage: vi.fn(),
    sendQuickPrompt: vi.fn(),
    resetSession: vi.fn(),
    stopGenerating: vi.fn(),
    renderMessage: (s: string) => s,
    scrollToBottom: vi.fn(),
  }),
}))
vi.mock('@/stores/agent', () => ({
  useAgentModelStore: () => ({ standaloneReady: true }),
}))
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ isStandalone: false }),
}))
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn(async () => undefined) }),
}))

import AiChatWindow from '../AiChatWindow.vue'
import { useChatStore } from '@/stores/chat'

const stubs = {
  'el-tooltip': { template: '<span><slot /></span>' },
  'el-button': {
    emits: ['click'],
    template: '<button v-bind="$attrs" @click="$emit(\'click\')"><slot /></button>',
  },
  'el-tag': { template: '<span><slot /></span>' },
  'el-input': { template: '<textarea />' },
  StateBlock: { template: '<div class="state-stub" />' },
  AiModelDialog: { template: '<div />' },
}

function mountWindow() {
  return mount(AiChatWindow, { global: { stubs } })
}

describe('AiChatWindow 收起/关闭', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('停靠态但面板已收起时不再强制显示', () => {
    const chat = useChatStore()
    chat.setDocked(true)
    chat.close()

    const wrapper = mountWindow()
    expect(wrapper.find('.ai-chat-window').exists()).toBe(false)
  })

  it('停靠态点关闭后面板消失，可再从悬浮球打开', async () => {
    const chat = useChatStore()
    chat.setDocked(true)
    chat.open()

    const wrapper = mountWindow()
    expect(wrapper.find('.ai-chat-window').exists()).toBe(true)

    await wrapper.find('[aria-label="关闭"]').trigger('click')
    expect(chat.visible).toBe(false)
    expect(wrapper.find('.ai-chat-window').exists()).toBe(false)
  })
})
