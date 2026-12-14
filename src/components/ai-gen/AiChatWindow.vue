<template>
  <!-- 单机模式（零出网）+ 还没配自己的模型：只给一块"先配模型"的引导面板。
       一旦填好 BYOK（你自己的模型服务地址 + 密钥），就走下面的正常面板 + 本机工具，
       推理只打用户填的那个端点，工具只打 127.0.0.1 引擎。**不要求在本机安装或运行模型**。
       这条引导是"客观前置条件"而不是付费锁：客户端已移除内置演示模型，单机下没配 BYOK 时
       正常对话面板发不出请求，所以这里必须显出来（不受 config/locks.ts 关锁影响）。 -->
  <div
    v-if="userStore.isStandalone && !models.standaloneReady && chatStore.visible"
    class="ai-chat-window is-docked ai-chat-locked"
    role="note"
    aria-label="单机模式需要先配置本机模型"
  >
    <div class="ai-chat-header">
      <div class="ai-chat-header-left">
        <span class="ai-chat-title">策略智能体</span>
        <el-tag size="small" type="info" effect="plain">本机 · 待配模型</el-tag>
      </div>
      <div class="ai-chat-header-right">
        <el-tooltip content="关闭" placement="bottom" :show-after="300">
          <el-button size="small" text :icon="Close" aria-label="关闭" title="关闭" @click="chatStore.close" />
        </el-tooltip>
      </div>
    </div>
    <div class="ai-chat-locked-body">
      <p>单机模式不连服务端，所以<strong>没有内置模型</strong>：填一条你自己的模型服务（接口地址 + 密钥）即可，token 费用由你直接付给该服务方。</p>
      <p><strong>不需要在本机安装或运行模型</strong>。填云端 OpenAI 兼容 / Anthropic 接口即可（如 DeepSeek、通义、GLM、OpenAI）；若你本机已经有推理服务在跑，也可以填它的地址。</p>
      <p>工具侧已限定为本机引擎的只读工具：引擎诊断 / 健康、策略库与模板、生成草稿、本机回测、持仓与风险总览、模拟盘、AI 预测、建议台账。</p>
      <div class="ai-chat-locked-actions">
        <el-button size="small" type="primary" @click="modelDialogRef?.open()">配置模型</el-button>
        <el-button size="small" @click="goSettings">去设置页</el-button>
      </div>
    </div>
    <!-- 这里必须有 dialog 实例：上面按钮走 modelDialogRef.open()，
         而正常面板里的那个实例在 v-else 分支、当前不会渲染，缺了就成了"点了没反应"。 -->
    <AiModelDialog ref="modelDialogRef" />
  </div>
  <teleport v-else to="body" :disabled="chatStore.docked">
    <transition name="ai-chat-window">
      <div
        v-if="chatStore.visible"
        ref="windowRef"
        class="ai-chat-window"
        :class="{ 'is-fullscreen': isMobile && !chatStore.docked, 'is-dragging': isDragging, 'is-docked': chatStore.docked }"
        :style="windowStyle"
        role="dialog"
        aria-label="策略智能体会话面板"
        aria-modal="false"
      >
        <!-- 头部（可拖拽） -->
        <div
          class="ai-chat-header"
          @mousedown="onDragStart"
          @touchstart="onDragStart"
        >
          <div class="ai-chat-header-left">
            <div class="ai-chat-header-icon">
              <svg viewBox="0 0 32 32" width="20" height="20" fill="none" xmlns="http://www.w3.org/2000/svg">
                <path d="M6 13L8 3L14 10Z" fill="currentColor" />
                <path d="M26 13L24 3L18 10Z" fill="currentColor" />
                <ellipse cx="16" cy="19" rx="11" ry="9" fill="currentColor" />
                <ellipse cx="12" cy="17" rx="1.5" ry="2.2" fill="#fff" />
                <ellipse cx="20" cy="17" rx="1.5" ry="2.2" fill="#fff" />
                <path d="M16 20.5L14.5 22L17.5 22Z" fill="#fff" />
                <path d="M16 22Q14 23.5 12.5 22.5" stroke="#fff" stroke-width="0.8" fill="none" stroke-linecap="round" />
                <path d="M16 22Q18 23.5 19.5 22.5" stroke="#fff" stroke-width="0.8" fill="none" stroke-linecap="round" />
                <line x1="4" y1="18" x2="9" y2="18.5" stroke="#fff" stroke-width="0.6" stroke-linecap="round" />
                <line x1="4" y1="20" x2="9" y2="20" stroke="#fff" stroke-width="0.6" stroke-linecap="round" />
                <line x1="28" y1="18" x2="23" y2="18.5" stroke="#fff" stroke-width="0.6" stroke-linecap="round" />
                <line x1="28" y1="20" x2="23" y2="20" stroke="#fff" stroke-width="0.6" stroke-linecap="round" />
              </svg>
            </div>
            <span class="ai-chat-title">策略智能体</span>
            <el-tag v-if="sessionId" size="small" type="info" effect="plain" class="ai-chat-session-tag">
              {{ sessionId.slice(0, 8) }}
            </el-tag>
          </div>
          <div class="ai-chat-header-right" @mousedown.stop @touchstart.stop>
            <el-tooltip content="模型设置" placement="bottom" :show-after="300">
              <el-button size="small" text :icon="Setting" aria-label="模型设置" title="模型设置" @click="modelDialogRef?.open()" />
            </el-tooltip>
            <el-tooltip content="新会话" placement="bottom" :show-after="300">
              <!-- 生成中也要能点：resetSession 内部会先 abort 当前流式请求再清空，
                  以前这里加了 :disabled="loading"，一旦流式卡住按钮就彻底点不动。 -->
              <el-button size="small" text :icon="Refresh" aria-label="新会话" title="新会话" @click="resetSession" />
            </el-tooltip>
            <el-tooltip :content="chatStore.docked ? '切换为浮窗' : '停靠到右侧'" placement="bottom" :show-after="300">
              <el-button
                size="small"
                text
                :icon="Grid"
                aria-label="切换停靠"
                title="切换停靠"
                @click="chatStore.setDocked(!chatStore.docked)"
              />
            </el-tooltip>
            <el-tooltip content="重置位置" placement="bottom" :show-after="300">
              <el-button v-if="!isMobile && !chatStore.docked" size="small" text :icon="Position" aria-label="重置位置" title="重置位置" @click="resetPosition" />
            </el-tooltip>
            <el-tooltip content="关闭" placement="bottom" :show-after="300">
              <el-button size="small" text :icon="Close" aria-label="关闭" title="关闭" @click="chatStore.close" />
            </el-tooltip>
          </div>
        </div>

        <!-- 消息列表 -->
        <div ref="msgListRef" class="ai-chat-body">
          <StateBlock v-if="messages.length === 0" title="向策略智能体描述需求，例如：写一个 5/20 均线突破策略，回测最近一年" />
          <div
            v-for="(msg, idx) in messages"
            :key="msg.id ?? idx"
            class="ai-chat-msg"
            :class="msg.role"
          >
            <div class="ai-chat-msg-avatar">{{ msg.role === 'user' ? '我' : msg.role === 'tool' ? '⚙' : '🐱' }}</div>
            <div class="ai-chat-msg-content">
              <div
                v-if="msg.role === 'assistant'"
                class="ai-chat-msg-text markdown-body"
                :class="{ 'is-error': msg.error }"
                v-html="renderMessage(msg.displayContent || msg.content)"
              />
              <MessageFidelity
                v-if="msg.role === 'assistant' && msg.fidelity && !msg.streaming"
                :total="msg.fidelity.total"
                :unmatched="msg.fidelity.unmatched"
                :issues="msg.fidelity.issues"
              />
              <!-- 工具调用只给一行结论（如「读取本机策略库 · 14 条」），原始返回收进「详情」，
                   不再把 JSON 直接铺在对话里（2026-12-04 反馈） -->
              <div v-else-if="msg.role === 'tool'" class="ai-chat-msg-text is-tool">
                <span class="ai-chat-tool-detail">{{ msg.content }}</span>
                <details v-if="msg.toolDetail" class="ai-chat-tool-more">
                  <summary>详情</summary>
                  <pre>{{ msg.toolDetail }}</pre>
                </details>
              </div>
              <div v-else class="ai-chat-msg-text">{{ msg.content }}</div>
              <span v-if="msg.streaming && !msg.content" class="ai-chat-typing">思考中…</span>
              <span v-if="msg.streaming && msg.content" class="ai-chat-cursor">▋</span>
            </div>
          </div>
        </div>

        <!-- 快捷指令 -->
        <div v-if="messages.length === 0" class="ai-chat-quick">
          <el-button
            v-for="q in quickPrompts"
            :key="q.label"
            size="small"
            round
            :disabled="loading"
            @click="sendQuickPrompt(q.prompt)"
          >
            {{ q.label }}
          </el-button>
        </div>

        <!-- 输入区 -->
        <div class="ai-chat-input">
          <el-input
            v-model="input"
            type="textarea"
            :rows="2"
            :disabled="loading"
            placeholder="输入消息，Enter 发送，Shift+Enter 换行"
            resize="none"
            @keydown.enter.exact.prevent="sendMessage"
          />
          <div class="ai-chat-input-actions">
            <el-button
              v-if="loading"
              size="small"
              type="danger"
              plain
              :icon="VideoPause"
              @click="stopGenerating"
            >
              停止
            </el-button>
            <el-button
              type="primary"
              size="small"
              :loading="loading"
              :disabled="!canSend"
              :icon="Promotion"
              @click="sendMessage"
            >
              发送
            </el-button>
          </div>
        </div>

        <!-- 缩放手柄（仅桌面端） -->
        <div
          v-if="!isMobile && !chatStore.docked"
          class="ai-chat-resize-handle"
          @mousedown="onResizeStart"
        />

        <AiModelDialog ref="modelDialogRef" />
      </div>
    </transition>
  </teleport>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { Refresh, Close, Position, Promotion, VideoPause, Grid, Setting } from '@element-plus/icons-vue'
import { useChatStore } from '@/stores/chat'
import { useUserStore } from '@/stores/user'
import { useAgentModelStore } from '@/stores/agent'
import { useRouter } from 'vue-router'
import { useAgentChat } from '@/composables/useAgentChat'
import MessageFidelity from '@/components/agent/MessageFidelity.vue'
import AiModelDialog from './AiModelDialog.vue'

const chatStore = useChatStore()
const userStore = useUserStore()
const models = useAgentModelStore()
const router = useRouter()
function goSettings() {
  router.push('/agent/settings').catch(() => {})
}
const {
  input,
  msgListRef,
  canSend,
  messages,
  loading,
  sessionId,
  quickPrompts,
  sendMessage,
  sendQuickPrompt,
  resetSession,
  stopGenerating,
  renderMessage,
  scrollToBottom,
} = useAgentChat()

const windowRef = ref<HTMLElement | null>(null)
const modelDialogRef = ref<InstanceType<typeof AiModelDialog> | null>(null)
const isDragging = ref(false)
const isResizing = ref(false)
const isMobile = ref(false)
/** 视口尺寸做成响应式：主窗口缩小时浮窗要跟着收窄，否则右侧/底部控件被裁掉 */
const viewport = ref({ w: window.innerWidth, h: window.innerHeight })

function checkMobile() {
  isMobile.value = window.innerWidth <= 768
  viewport.value = { w: window.innerWidth, h: window.innerHeight }
}

function onWindowResize() {
  checkMobile()
  clampIntoView()
}

const windowStyle = computed(() => {
  if (isMobile.value || chatStore.docked) {
    return {}
  }
  const { w: vw, h: vh } = viewport.value
  const pos = chatStore.position
  const sz = chatStore.size
  // 尺寸不超过视口；位置也不超出右/下边界
  const width = Math.min(sz.width, vw - 8)
  const height = Math.min(sz.height, vh - 8)
  const x = pos.x === -1
    ? vw - width - 32
    : Math.min(Math.max(0, pos.x), Math.max(0, vw - width))
  const y = pos.y === -1
    ? vh - height - 32
    : Math.min(Math.max(0, pos.y), Math.max(0, vh - height))
  return {
    left: `${x}px`,
    top: `${y}px`,
    width: `${width}px`,
    height: `${height}px`,
  }
})

function resetPosition() {
  chatStore.resetPosition()
}

// ==================== 拖拽 ====================
let dragStartX = 0
let dragStartY = 0
let dragOriginX = 0
let dragOriginY = 0

function onDragStart(e: MouseEvent | TouchEvent) {
  if (isMobile.value || chatStore.docked) return
  const target = e.target as HTMLElement
  if (target.closest('.ai-chat-header-right')) return

  isDragging.value = true
  const point = 'touches' in e ? e.touches[0] : e
  dragStartX = point.clientX
  dragStartY = point.clientY

  const pos = chatStore.position
  dragOriginX = pos.x === -1 ? window.innerWidth - chatStore.size.width - 32 : pos.x
  dragOriginY = pos.y === -1 ? window.innerHeight - chatStore.size.height - 32 : pos.y

  document.addEventListener('mousemove', onDragMove)
  document.addEventListener('mouseup', onDragEnd)
  document.addEventListener('touchmove', onDragMove, { passive: false })
  document.addEventListener('touchend', onDragEnd)
}

function onDragMove(e: MouseEvent | TouchEvent) {
  if (!isDragging.value) return
  e.preventDefault()
  const point = 'touches' in e ? e.touches[0] : e
  const dx = point.clientX - dragStartX
  const dy = point.clientY - dragStartY
  let newX = dragOriginX + dx
  let newY = dragOriginY + dy

  const sz = chatStore.size
  newX = Math.max(0, Math.min(newX, window.innerWidth - sz.width))
  newY = Math.max(0, Math.min(newY, window.innerHeight - 40))

  chatStore.setPosition({ x: newX, y: newY })
}

function onDragEnd() {
  isDragging.value = false
  document.removeEventListener('mousemove', onDragMove)
  document.removeEventListener('mouseup', onDragEnd)
  document.removeEventListener('touchmove', onDragMove)
  document.removeEventListener('touchend', onDragEnd)
}

// ==================== 缩放 ====================
let resizeStartX = 0
let resizeStartY = 0
let resizeOriginW = 0
let resizeOriginH = 0

const MIN_WIDTH = 320
const MIN_HEIGHT = 400
const MAX_WIDTH = 800
const MAX_HEIGHT = 900

function onResizeStart(e: MouseEvent) {
  e.preventDefault()
  isResizing.value = true
  resizeStartX = e.clientX
  resizeStartY = e.clientY
  resizeOriginW = chatStore.size.width
  resizeOriginH = chatStore.size.height

  document.addEventListener('mousemove', onResizeMove)
  document.addEventListener('mouseup', onResizeEnd)
}

function onResizeMove(e: MouseEvent) {
  if (!isResizing.value) return
  const dw = e.clientX - resizeStartX
  const dh = e.clientY - resizeStartY
  const newW = Math.max(MIN_WIDTH, Math.min(resizeOriginW + dw, MAX_WIDTH))
  const newH = Math.max(MIN_HEIGHT, Math.min(resizeOriginH + dh, MAX_HEIGHT))
  chatStore.setSize({ width: newW, height: newH })
}

function onResizeEnd() {
  isResizing.value = false
  document.removeEventListener('mousemove', onResizeMove)
  document.removeEventListener('mouseup', onResizeEnd)
}

// ==================== ESC 关闭 ====================
function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && chatStore.visible) {
    chatStore.close()
  }
}

// ==================== 生命周期 ====================
onMounted(() => {
  checkMobile()
  window.addEventListener('resize', onWindowResize)
  window.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  window.removeEventListener('resize', onWindowResize)
  window.removeEventListener('keydown', onKeydown)
  document.removeEventListener('mousemove', onDragMove)
  document.removeEventListener('mouseup', onDragEnd)
  document.removeEventListener('mousemove', onResizeMove)
  document.removeEventListener('mouseup', onResizeEnd)
})

/**
 * 浮窗位置会持久化：换显示器或改分辨率后可能落在屏幕外，
 * 表现就是"小窗口关不掉、点不动"（连关闭按钮都在可视区外）。打开时先拉回可视区。
 */
function clampIntoView() {
  if (chatStore.docked || isMobile.value) return
  const pos = chatStore.position
  if (pos.x === -1 || pos.y === -1) return
  const sz = chatStore.size
  // 按"实际可显示尺寸"算边界：窗口比浮窗还小时，浮窗顶部/左侧仍要能看到
  const w = Math.min(sz.width, window.innerWidth - 8)
  const h = Math.min(sz.height, window.innerHeight - 8)
  const maxX = Math.max(0, window.innerWidth - w)
  const maxY = Math.max(0, window.innerHeight - h)
  const x = Math.min(Math.max(0, pos.x), maxX)
  const y = Math.min(Math.max(0, pos.y), maxY)
  if (x !== pos.x || y !== pos.y) chatStore.setPosition({ x, y })
}

watch(
  () => chatStore.visible,
  (v) => {
    if (v) {
      clampIntoView()
      nextTick(() => scrollToBottom())
    }
  },
)

watch(
  () => chatStore.messages.length,
  () => scrollToBottom(),
)

// ==================== 场景化入口：外部注入 prompt 后自动发送 ====================
watch(
  () => chatStore.pendingPrompt,
  (p) => {
    if (!p) return
    input.value = p
    chatStore.pendingPrompt = ''
    nextTick(() => sendMessage())
  },
  { immediate: true },
)
</script>

<style scoped lang="scss">
@use './styles/ai-chat.scss';

/* 单机模式的"待配模型"面板：沿用停靠态尺寸，只放说明，不承载会话 */
.ai-chat-locked {
  .ai-chat-locked-body {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 16px;
    font-size: var(--kk-font-size-body);
    line-height: 1.7;
    color: var(--el-text-color-regular);

    p { margin: 0; }

    code {
      font-size: var(--kk-font-size-sm);
      padding: 1px 4px;
      border-radius: var(--kk-radius-tag);
      background: var(--el-fill-color-light);
    }

    .ai-chat-locked-actions {
      display: flex;
      gap: 8px;
      margin-top: 4px;
    }
  }
}
</style>