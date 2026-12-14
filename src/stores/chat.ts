import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import type { FidelityIssue } from '@/utils/numberFidelity'

export interface ChatWindowPosition {
  x: number
  y: number
}

export interface ChatWindowSize {
  width: number
  height: number
}

export interface ChatMessage {
  id?: string | number
  /** tool：Agent 工具调用过程（只读展示，不参与模型上下文） */
  role: 'user' | 'assistant' | 'tool'
  content: string
  streaming?: boolean
  error?: boolean
  /** 工具调用消息的工具名 */
  toolName?: string
  /**
   * 工具原始返回（JSON 文本）。默认不展示，只在气泡的「详情」里按需展开：
   * 早前直接把前 200 字塞进 content，用户看到的就是 `{"count":14,"items":[...` 这种，
   * 像是把思考过程/调试日志甩在了对话里。
   */
  toolDetail?: string
  /**
   * 数字校验后的正文（已插入「（未核实）」标注）。为空时回落到 content，
   * 所以旧消息、流式中的消息都不受影响。
   */
  displayContent?: string
  /** 本轮回答的数字校验统计，渲染在气泡底部（可展开看具体哪几个数） */
  fidelity?: {
    total: number
    unmatched: number
    issues: FidelityIssue[]
  }
  timestamp: number
}

const STORAGE_KEY = 'ai_chat_window_state'
// Agent 形态：AI 面板默认常驻在窗口右侧（停靠），而不是悬浮球弹出的浮窗。
// 用户可一键切回浮窗模式，选择会持久化。
const DOCK_KEY = 'ai_chat_dock_state'

const DEFAULT_POSITION: ChatWindowPosition = { x: -1, y: -1 }
const DEFAULT_SIZE: ChatWindowSize = { width: 420, height: 600 }

function loadDockState(): boolean {
  try {
    const raw = localStorage.getItem(DOCK_KEY)
    if (raw === '0') return false
    if (raw === '1') return true
  } catch {
    // ignore
  }
  return true
}

function loadPersistedState(): { position: ChatWindowPosition; size: ChatWindowSize } {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) {
      const parsed = JSON.parse(raw)
      return {
        position: parsed.position ?? DEFAULT_POSITION,
        size: parsed.size ?? DEFAULT_SIZE,
      }
    }
  } catch {
    // ignore
  }
  return { position: DEFAULT_POSITION, size: DEFAULT_SIZE }
}

export const useChatStore = defineStore('chat', () => {
  const persisted = loadPersistedState()

  const visible = ref(false)
  const position = ref<ChatWindowPosition>(persisted.position)
  const size = ref<ChatWindowSize>(persisted.size)
  // 是否停靠在主窗口右侧（Agent 形态默认 true）
  const docked = ref<boolean>(loadDockState())

  const sessionId = ref('')
  const messages = ref<ChatMessage[]>([])
  const loading = ref(false)

  const pendingPrompt = ref('')

  const unreadCount = ref(0)

  /** Agent 会话累计用量（状态栏 Token 展示） */
  const usage = ref({ promptTokens: 0, completionTokens: 0 })
  /** 最近一次实际走到的模型标识（状态栏展示） */
  const lastModel = ref('')

  function addUsage(used: { promptTokens: number; completionTokens: number; model?: string }) {
    usage.value.promptTokens += used.promptTokens || 0
    usage.value.completionTokens += used.completionTokens || 0
    if (used.model) lastModel.value = used.model
  }

  function open() {
    visible.value = true
    unreadCount.value = 0
  }

  function injectPrompt(prompt: string) {
    if (!prompt) return
    pendingPrompt.value = prompt
    open()
  }

  function close() {
    // 停靠状态下点关闭，等同于收起右侧面板（保留停靠偏好，不做成浮窗）
    visible.value = false
  }

  function setDocked(value: boolean) {
    docked.value = value
    try {
      localStorage.setItem(DOCK_KEY, value ? '1' : '0')
    } catch {
      // ignore
    }
    if (value) {
      // 停靠时面板常显，清理未读
      visible.value = true
      unreadCount.value = 0
    }
  }

  function toggle() {
    if (visible.value) {
      close()
    } else {
      open()
    }
  }

  function setPosition(pos: ChatWindowPosition) {
    position.value = pos
  }

  function setSize(s: ChatWindowSize) {
    size.value = s
  }

  function resetPosition() {
    position.value = { ...DEFAULT_POSITION }
  }

  /**
   * 清空会话（「新会话」按钮）。
   *
   * 必须**原地清空**，不能 `messages.value = []`：
   * Pinia 的 setup store 会把 ref 解包成值，`useAgentChat()` 返回的 `messages`
   * 在组件 setup 期就被固定成这个数组对象。重新赋值等于换了个新数组，而模板
   * 还指着旧的那个 —— 表现就是"点了新会话/重置，旧消息原样留在面板里，
   * 像是按钮没生效"。splice 保持引用不变，界面和 watch 才能跟着清空。
   */
  function resetSession() {
    sessionId.value = ''
    messages.value.splice(0, messages.value.length)
    loading.value = false
  }

  function addMessage(msg: ChatMessage) {
    messages.value.push(msg)
    if (!visible.value && msg.role === 'assistant') {
      unreadCount.value++
    }
  }

  function updateLastAssistantContent(delta: string) {
    const last = messages.value[messages.value.length - 1]
    if (last && last.role === 'assistant' && last.streaming) {
      last.content += delta
    }
  }

  /** 用整段文本覆盖最后一条 assistant（Agent 引擎按增量维护内容，UI 侧定时同步）。 */
  function setLastAssistantContent(text: string) {
    const last = messages.value[messages.value.length - 1]
    if (last && last.role === 'assistant') {
      last.content = text
    }
  }

  /** 工具调用过程消息：先显示"正在调用"，结果回来后就地更新。 */
  function lastToolMessage() {
    for (let i = messages.value.length - 1; i >= 0; i--) {
      const m = messages.value[i]
      if (m.role === 'tool') return m
      if (m.role === 'assistant') return null
    }
    return null
  }

  function updateLastTool(content: string, done = false, detail?: string) {
    const m = lastToolMessage()
    if (m) {
      m.content = content
      if (detail !== undefined) m.toolDetail = detail
      if (done) m.streaming = false
    }
  }

  function finishLastAssistant() {
    const last = messages.value[messages.value.length - 1]
    if (last && last.role === 'assistant') {
      last.streaming = false
    }
  }

  /**
   * 给本轮最后一条回答贴数字校验结果。
   * 从后往前找 assistant：工具消息会排在回答后面，不能直接取末条。
   */
  function attachFidelity(report: {
    annotated: string
    total: number
    issues: FidelityIssue[]
  }) {
    for (let i = messages.value.length - 1; i >= 0; i--) {
      const m = messages.value[i]
      if (m.role !== 'assistant' || m.error) continue
      m.displayContent = report.annotated
      m.fidelity = {
        total: report.total,
        unmatched: report.issues.length,
        issues: report.issues,
      }
      return
    }
  }

  watch(
    [position, size],
    ([pos, sz]) => {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({ position: pos, size: sz }))
      } catch {
        // ignore
      }
    },
    { deep: true },
  )

  return {
    visible,
    position,
    size,
    docked,
    sessionId,
    messages,
    loading,
    pendingPrompt,
    unreadCount,
    usage,
    lastModel,
    addUsage,
    open,
    injectPrompt,
    close,
    toggle,
    setDocked,
    setPosition,
    setSize,
    resetPosition,
    resetSession,
    addMessage,
    updateLastAssistantContent,
    setLastAssistantContent,
    updateLastTool,
    finishLastAssistant,
    attachFidelity,
  }
})