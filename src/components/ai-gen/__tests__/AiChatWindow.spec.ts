import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { ref } from 'vue'

// 用例要能往消息列表塞数据，所以 ref 提到模块级；模板读的是同一个 ref。
const mockMessages = ref<any[]>([])

vi.mock('@/composables/useAgentChat', () => ({
  useAgentChat: () => ({
    input: ref(''),
    msgListRef: ref(null),
    canSend: ref(false),
    messages: mockMessages,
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

describe('AiChatWindow 工具调用气泡', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
    mockMessages.value = []
  })

  it('只显示一行结论，原始 JSON 收在默认收起的「详情」里', async () => {
    const chat = useChatStore()
    chat.open()
    mockMessages.value = [
      {
        role: 'tool',
        toolName: 'strategy.list_local',
        content: '读取本机策略库 · 14 条',
        toolDetail: '{\n  "count": 14,\n  "items": [\n    { "id": "strat-367594df81be" }\n  ]\n}',
        done: true,
        timestamp: 1,
      },
    ]

    const wrapper = mountWindow()
    const text = wrapper.find('.ai-chat-msg-text.is-tool')
    const summaryLine = text.find('.ai-chat-tool-detail')
    expect(summaryLine.text()).toBe('读取本机策略库 · 14 条')
    // 内部工具名和裸 JSON 都不该出现在正文那一行里
    expect(summaryLine.text()).not.toContain('strategy.list_local')
    expect(summaryLine.text()).not.toContain('"count": 14')

    const more = wrapper.find('details.ai-chat-tool-more')
    expect(more.exists()).toBe(true)
    // 默认收起，展开才看得到原始返回
    expect(more.attributes('open')).toBeUndefined()
    expect(more.find('pre').text()).toContain('strat-367594df81be')
  })

  it('没有详情时不出「详情」入口', async () => {
    const chat = useChatStore()
    chat.open()
    mockMessages.value = [
      { role: 'tool', toolName: 'local.diagnose', content: '检查本机引擎 · 完成', done: true, timestamp: 1 },
    ]

    const wrapper = mountWindow()
    expect(wrapper.find('details.ai-chat-tool-more').exists()).toBe(false)
  })
})
