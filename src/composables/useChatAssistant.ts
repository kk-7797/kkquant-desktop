import { ref, nextTick, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { useChatStore } from '@/stores/chat'
import { chatAssistant, type DialogGenResp } from '@/api/modules/ai'
import { unwrapApi } from '@/utils/api-response'
import { useMarkdown } from '@/composables/useMarkdown'

export const chatQuickPrompts = [
  { label: '帮助', prompt: '你能帮我做什么？' },
  { label: '策略', prompt: '帮我写一个双均线交叉策略' },
  { label: '分析', prompt: '分析今日大盘走势' },
  { label: '代码', prompt: '解释这段 Python 代码的作用' },
]

export function useChatAssistant() {
  const store = useChatStore()
  const { renderMarkdown } = useMarkdown()

  const input = ref('')
  const msgListRef = ref<HTMLElement | null>(null)
  let abortController: AbortController | null = null

  const canSend = computed(() => input.value.trim().length > 0 && !store.loading)

  function scrollToBottom() {
    nextTick(() => {
      if (msgListRef.value) {
        msgListRef.value.scrollTop = msgListRef.value.scrollHeight
      }
    })
  }

  function resetSession() {
    stopGenerating()
    store.resetSession()
    store.loading = false
  }

  function sendQuickPrompt(prompt: string) {
    input.value = prompt
    sendMessage()
  }

  async function sendMessage() {
    const text = input.value.trim()
    if (!text || store.loading) return

    input.value = ''
    store.addMessage({ role: 'user', content: text, timestamp: Date.now() })
    store.loading = true
    scrollToBottom()

    store.addMessage({
      role: 'assistant',
      content: '',
      streaming: true,
      timestamp: Date.now(),
    })

    abortController = new AbortController()

    try {
      const res = await chatAssistant({
        sessionId: store.sessionId || undefined,
        message: text,
      })
      const resp = unwrapApi<DialogGenResp>(res)
      if (resp.sessionId) store.sessionId = resp.sessionId

      const last = store.messages[store.messages.length - 1]
      if (last && last.role === 'assistant') {
        last.content = resp.message || '(AI 未返回文本内容)'
        last.streaming = false
      }
    } catch (e: unknown) {
      if (e instanceof DOMException && e.name === 'AbortError') {
        const last = store.messages[store.messages.length - 1]
        if (last && last.role === 'assistant' && last.streaming) {
          last.content = last.content || '(已停止)'
          last.streaming = false
        }
      } else {
        const errMsg = e instanceof Error ? e.message : String(e)
        const last = store.messages[store.messages.length - 1]
        if (last && last.role === 'assistant') {
          last.content = `调用失败: ${errMsg}`
          last.streaming = false
          last.error = true
        }
        ElMessage.error(errMsg)
      }
    } finally {
      store.loading = false
      abortController = null
      scrollToBottom()
    }
  }

  function stopGenerating() {
    if (abortController) {
      abortController.abort()
      abortController = null
    }
    store.finishLastAssistant()
    store.loading = false
  }

  function renderMessage(content: string): string {
    return renderMarkdown(content)
  }

  return {
    input,
    msgListRef,
    canSend,
    messages: store.messages,
    loading: store.loading,
    sessionId: store.sessionId,
    quickPrompts: chatQuickPrompts,
    sendMessage,
    sendQuickPrompt,
    resetSession,
    stopGenerating,
    renderMessage,
    scrollToBottom,
  }
}