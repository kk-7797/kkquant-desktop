import { ref, reactive } from 'vue'
import { aiDialogStream, agentExecuteStream } from '@/api/modules/ai'
import { useCache } from '@/composables/useCache'
import { useTray } from '@/composables/useTray'

export interface ThoughtStep {
  type: 'thought' | 'tool_call' | 'tool_result' | 'final_answer' | 'error'
  content: string
  timestamp: number
}

export interface ChatMessage {
  role: 'user' | 'assistant'
  content: string
  status?: 'streaming' | 'error'
  thoughtProcess?: ThoughtStep[]
}

export type ChatMode = 'dialog' | 'agent' | 'team'

export const testQuickPrompts = [
  { label: 'kk-system 单测', prompt: '对 kk-system 模块做全量单元测试,覆盖核心业务逻辑分支与异常分支,生成测试计划' },
  { label: 'kk-quant 单测', prompt: '对 kk-quant 量化交易模块做单元测试,覆盖信号生成、止损止盈、持仓计算,生成测试计划' },
  { label: '登录接口', prompt: '测试登录接口的边界条件:空用户名、超长密码、特殊字符注入、错误密码、并发登录、token 过期' },
  { label: '回测引擎', prompt: '测试回测引擎数据对齐:日线/分钟级数据、停牌跳过、前复权/后复权、多标的组合回测' },
  { label: '集成测试', prompt: '对 kk-gateway→kk-system→kk-quant 调用链做集成测试,覆盖跨服务调用、事务回滚、消息队列消费' },
  { label: '前端 E2E', prompt: '对前端关键路径做 Playwright E2E 测试:登录、策略创建、回测执行、监控大屏' },
]

const SESSION_CACHE_KEY = 'test-chat-session'

export function useTestChat() {
  const messages = ref<ChatMessage[]>([])
  const input = ref('')
  const loading = ref(false)
  const sessionId = ref<string | null>(null)
  const msgListRef = ref<HTMLElement | null>(null)
  const isStreaming = ref(false)
  const mode = ref<ChatMode>('dialog')
  const channelId = ref<number | undefined>(undefined)
  const agentId = ref<number | undefined>(undefined)
  const teamId = ref<number | undefined>(undefined)

  let abortController: AbortController | null = null

  const { setCache, getCache } = useCache()
  const { sendNotification } = useTray()

  function scrollToBottom() {
    requestAnimationFrame(() => {
      if (msgListRef.value) {
        msgListRef.value.scrollTop = msgListRef.value.scrollHeight
      }
    })
  }

  function resetSession() {
    if (abortController) abortController.abort()
    messages.value = []
    sessionId.value = null
    loading.value = false
    isStreaming.value = false
    saveSession()
  }

  function saveSession() {
    try {
      setCache(SESSION_CACHE_KEY, JSON.stringify({
        messages: messages.value,
        sessionId: sessionId.value,
        mode: mode.value,
      }))
    } catch { /* ignore */ }
  }

  async function loadSession() {
    try {
      const saved = await getCache(SESSION_CACHE_KEY)
      if (saved) {
        const data = JSON.parse(saved)
        messages.value = data.messages || []
        sessionId.value = data.sessionId || null
        mode.value = data.mode || 'dialog'
      }
    } catch { /* ignore */ }
  }

  loadSession()

  async function sendMessage() {
    const text = input.value.trim()
    if (!text || loading.value) return

    messages.value.push({ role: 'user', content: text })
    input.value = ''
    scrollToBottom()

    const assistantMsg = reactive<ChatMessage>({
      role: 'assistant',
      content: '',
      status: 'streaming',
    })
    messages.value.push(assistantMsg)
    loading.value = true
    isStreaming.value = true

    abortController = new AbortController()

    try {
      if (mode.value === 'agent' && agentId.value) {
        await agentExecuteStream(agentId.value, {
          userInput: text,
          channelId: channelId.value,
        }, {
          signal: abortController.signal,
          onChunk: (chunk) => {
            assistantMsg.content += chunk
            scrollToBottom()
          },
          onDone: () => {
            assistantMsg.status = undefined
            sendNotification('AI 测试完成', '测试计划已生成完毕')
          },
          onError: (err) => {
            assistantMsg.status = 'error'
            assistantMsg.content = `错误: ${err}`
          },
        })
      } else {
        await aiDialogStream({
          scene: 'test',
          userInput: text,
          channelId: channelId.value,
          teamId: teamId.value,
        }, {
          signal: abortController.signal,
          onChunk: (chunk) => {
            assistantMsg.content += chunk
            scrollToBottom()
          },
          onDone: () => {
            assistantMsg.status = undefined
            sendNotification('AI 测试完成', '测试计划已生成完毕')
          },
          onError: (err) => {
            assistantMsg.status = 'error'
            assistantMsg.content = `错误: ${err}`
          },
        })
      }
    } catch (e) {
      assistantMsg.status = 'error'
      assistantMsg.content = `请求失败: ${e instanceof Error ? e.message : String(e)}`
    } finally {
      loading.value = false
      isStreaming.value = false
      abortController = null
      saveSession()
      scrollToBottom()
    }
  }

  function sendQuickPrompt(prompt: string) {
    input.value = prompt
    sendMessage()
  }

  function stopStreaming() {
    if (abortController) abortController.abort()
    loading.value = false
    isStreaming.value = false
  }

  function retry() {
    const lastUser = [...messages.value].reverse().find((m) => m.role === 'user')
    if (lastUser) {
      messages.value = messages.value.filter((m) => m !== messages.value[messages.value.length - 1])
      input.value = lastUser.content
      sendMessage()
    }
  }

  return {
    messages,
    input,
    loading,
    sessionId,
    msgListRef,
    isStreaming,
    mode,
    channelId,
    agentId,
    teamId,
    resetSession,
    sendQuickPrompt,
    sendMessage,
    stopStreaming,
    retry,
  }
}