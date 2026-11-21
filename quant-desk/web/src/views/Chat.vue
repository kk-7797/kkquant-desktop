<script setup lang="ts">
import { ref, nextTick, onMounted, computed } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { CircleCheckFilled } from '@element-plus/icons-vue'
import { api, errText } from '../api'
import type { Health, TradeChannelStatus } from '../api'

const props = defineProps<{ health: Health | null }>()

// 章鱼 SVG（科技渐变风，viewBox 0 0 64 64，随容器尺寸自适应，defs 自包含）
const octoSvg = `
<svg viewBox="0 0 64 64" width="100%" height="100%">
  <defs>
    <linearGradient id="chatOctoGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#818cf8" />
      <stop offset="100%" stop-color="#a78bfa" />
    </linearGradient>
    <linearGradient id="chatOctoGradDark" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#6366f1" />
      <stop offset="100%" stop-color="#8b5cf6" />
    </linearGradient>
  </defs>
  <ellipse cx="32" cy="24" rx="18" ry="20" fill="url(#chatOctoGradDark)"/>
  <path d="M16 40 C11 49 11 55 18 58 C23 55 21 48 21 42 Z" fill="url(#chatOctoGrad)"/>
  <path d="M24 44 C19 53 21 59 28 60 C33 57 30 50 29 44 Z" fill="url(#chatOctoGrad)"/>
  <path d="M32 46 C27 55 29 61 36 60 C41 57 38 50 37 46 Z" fill="url(#chatOctoGrad)"/>
  <path d="M40 44 C45 53 43 59 36 60 C31 57 34 50 35 44 Z" fill="url(#chatOctoGrad)"/>
  <path d="M48 40 C53 49 53 55 46 58 C41 55 43 48 43 42 Z" fill="url(#chatOctoGrad)"/>
  <ellipse cx="25" cy="22" rx="3.4" ry="4" fill="#fff"/>
  <ellipse cx="39" cy="22" rx="3.4" ry="4" fill="#fff"/>
  <circle cx="25.5" cy="23" r="1.9" fill="#1e1b4b"/>
  <circle cx="39.5" cy="23" r="1.9" fill="#1e1b4b"/>
  <circle cx="24.7" cy="21.8" r="0.75" fill="#fff"/>
  <circle cx="38.7" cy="21.8" r="0.75" fill="#fff"/>
</svg>`

interface ToolCall {
  name: string
  args: Record<string, any>
  result: string
  ok: boolean
  duration_ms: number
}

interface ChatMessage {
  id: string
  role: 'user' | 'agent'
  text?: string
  toolCalls?: ToolCall[]
  adviceCard?: any | null
  pending?: boolean
  expandedTools?: boolean
}

const messages = ref<ChatMessage[]>([])
const input = ref('')
const sending = ref(false)
const inputRef = ref<HTMLTextAreaElement>()

const quickPrompts = [
  { label: '盘前简报', prompt: '给我一份盘前简报', icon: '🌅' },
  { label: '诊断个股', prompt: '诊断 600000', icon: '🔍' },
  { label: '我要下单', prompt: '买入 600000 1000 股', icon: '🛒' },
  { label: '盘后复盘', prompt: '做一次盘后复盘', icon: '📊' },
  { label: '扫描信号', prompt: '扫描我的自选股信号', icon: '📡' },
  { label: '风险体检', prompt: '给我的账户做一次风险体检', icon: '🛡️' },
]

// --- 执行通道（建议卡片「确认执行」时使用的通道，与 Trade.vue 同口径） --------
const channel = ref<'guling' | 'fqgate'>('guling')
const channelName = computed(() => channel.value === 'fqgate' ? 'FQGate 直连' : 'guling 通道')
const channelStatus = ref<TradeChannelStatus[]>([])
const channelLoading = ref(false)
const channelStatusError = ref('')
function statusOf(code: string): TradeChannelStatus | undefined {
  return channelStatus.value.find((c) => (c?.spec?.code ?? '') === code)
}
function blockersOf(code: string): string[] {
  return (statusOf(code)?.enablement?.blockers ?? []).filter((b) => !!b)
}
function codesOf(code: string): string[] {
  return statusOf(code)?.enablement?.blocker_codes ?? []
}
/**
 * 硬阻塞：缺令牌（程序化下单必 503）/ 通道不可达，一律不代用户发单。
 *
 * 例外（红线 1）：guling 是 FQGate 查询被 501 挡住期间唯一的应急执行通道，
 * 永不硬拒。它的 PreGate 只反映「此刻 TraderHub 是否连着」，是可恢复的运行时
 * 状态（用户随时可拉起 guling-trader.exe）；若把它当硬阻塞，重启后
 * blocker_codes=['pregate_blocked'] 会让 AI 代发单在最需要应急时直接拒绝，
 * 连知情确认都不给。guling 的 blockers 仍会在 confirmAdvice 里如实展示并
 * 走知情确认，最终由引擎返回真实结果，不猜、不静默放行。
 */
const EMERGENCY_CHANNEL = 'guling'
function channelHardBlocked(code: string): boolean {
  if (code === EMERGENCY_CHANNEL) return false
  const en = statusOf(code)?.enablement
  if (!en) return false
  if (!Array.isArray(en.blocker_codes)) return blockersOf(code).length > 0
  return en.blocker_codes.some((c) => c === 'token_missing' || c === 'pregate_blocked')
}
/** 预演态：能下单但不发真实包；不禁用，只做知情确认 */
function isPreviewOnly(code: string): boolean {
  const codes = codesOf(code)
  return codes.length > 0 && codes.every((c) => c === 'allow_live_off')
}
async function loadChannelStatus() {
  channelLoading.value = true
  try {
    const r = await api.tradeChannels()
    channelStatus.value = r?.channels ?? []
    channelStatusError.value = ''
  } catch (e) {
    // 探测失败不锁死通道：只提示「原因未知」，应急通道（guling）始终可选
    channelStatus.value = []
    channelStatusError.value = `通道前置状态不可用：${errText(e)}`
  } finally {
    channelLoading.value = false
  }
}
onMounted(loadChannelStatus)

let idSeq = 0
const nextId = () => `m${++idSeq}`

async function send(text?: string) {
  const content = (text ?? input.value).trim()
  if (!content || sending.value) return
  input.value = ''
  messages.value.push({ id: nextId(), role: 'user', text: content })

  const agentMsg: ChatMessage = {
    id: nextId(), role: 'agent', pending: true,
    text: '', toolCalls: [], expandedTools: true,
  }
  messages.value.push(agentMsg)
  sending.value = true
  await scrollBottom()

  try {
    // 最短展示 1.5s，让章鱼游动 + 上升气泡动画可见
    const [r] = await Promise.all([
      api.chat(content),
      new Promise(res => setTimeout(res, 1500)),
    ])
    agentMsg.text = r.reply
    agentMsg.toolCalls = r.tool_calls || []
    agentMsg.adviceCard = r.advice_card || null
  } catch (e) {
    agentMsg.text = `出错了：${errText(e)}`
  } finally {
    agentMsg.pending = false
    sending.value = false
    await scrollBottom()
  }
}

async function scrollBottom() {
  await nextTick()
  const el = document.querySelector('.chat-stream')
  if (el) el.scrollTop = el.scrollHeight
}

function useQuick(p: { prompt: string }) {
  send(p.prompt)
}

// --- 建议卡片操作：确认执行 / 拒绝 ---------------------------------------
const cardBusy = ref<string | null>(null)

async function confirmAdvice(m: ChatMessage) {
  const card = m.adviceCard
  if (!card || cardBusy.value) return

  const target = channel.value
  // AI 建议卡片是「代用户确认发单」，比人工下单更保守：硬阻塞直接拒绝，不做知情放行。
  // 例外是 guling 应急通道（见 channelHardBlocked）：它永不硬拒，其余 blockers
  // 仍走下面的知情确认，由引擎返回真实结果，不猜价、不静默放行。
  if (channelHardBlocked(target)) {
    ElMessage.error(`${channelName.value} 当前不可下单：${blockersOf(target).join('；') || '原因未知'}`)
    return
  }
  // fqgate 只支持限价单且必须带价；建议卡片可能没有价格，绝不猜价
  if (target === 'fqgate' && !(Number(card.price) > 0)) {
    ElMessage.error('FQGate 通道只支持限价单且必须带价：该建议无有效限价，请切回 guling 通道或补充价格')
    return
  }
  const blockers = blockersOf(target)
  if (blockers.length) {
    const preview = isPreviewOnly(target)
    try {
      await ElMessageBox.confirm(
        `${channelName.value} 尚有 ${blockers.length} 项启用前置未完成：\n${blockers.map((b) => '· ' + b).join('\n')}\n\n` +
        (preview ? '当前为预演态：只走 dry-run，不会发出真实委托。' : '继续提交可能被引擎拒绝。') +
        ' 是否仍要执行这条建议？',
        preview ? '通道处于预演态' : '通道启用前置未完成',
        { type: 'warning', confirmButtonText: '仍要执行', cancelButtonText: '返回' },
      )
    } catch { return }
  }

  cardBusy.value = card.advice_id || 'no-id'
  try {
    if (card.advice_id) {
      // 先标记 accepted，再下单（下单成功后后端会自动标记 executed）
      await api.adviceDecide(card.advice_id, 'accept')
    }
    const r = await api.placeOrder({
      side: card.side,
      stock_no: card.symbol,
      amount: card.qty,
      price: card.price,
      order_type: 'LIMIT',
      advice_id: card.advice_id || null,
      channel: target,
    })
    card.exec_channel = target
    card.status = r.ok ? 'executed' : 'failed'
    card.order_result = r
    ElMessage.success(r.ok ? '订单已提交' : `下单失败：${r.message || '未知错误'}`)
  } catch (e) {
    card.status = 'failed'
    ElMessage.error(`下单失败：${errText(e)}`)
  } finally {
    cardBusy.value = null
  }
}

async function rejectAdvice(m: ChatMessage) {
  const card = m.adviceCard
  if (!card || cardBusy.value) return
  cardBusy.value = card.advice_id || 'no-id'
  try {
    if (card.advice_id) {
      await api.adviceDecide(card.advice_id, 'reject')
    }
    card.status = 'rejected'
    ElMessage.info('已拒绝该建议')
  } catch (e) {
    ElMessage.error(`操作失败：${errText(e)}`)
  } finally {
    cardBusy.value = null
  }
}

function formatMarkdown(text: string): string {
  // 轻量 Markdown：标题、加粗、列表、换行
  return text
    .replace(/^### (.+)$/gm, '<h3>$1</h3>')
    .replace(/^## (.+)$/gm, '<h2>$1</h2>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/^- (.+)$/gm, '<li>$1</li>')
    .replace(/\n/g, '<br>')
}

onMounted(() => {
  // 欢迎语
  messages.value.push({
    id: nextId(), role: 'agent',
    text: '我是 **QuantDesk 首席量化交易员 Octop**，跑在你自己的机器上。\n\n' +
          '行情、持仓、回测、下单——说一句你想干什么。下单前我会先核对行情和风控，' +
          'dry_run 开启时只出建议不下单。',
    toolCalls: [], expandedTools: false,
  })
})
</script>

<template>
  <div class="chat-page">
    <!-- Agent 身份条 -->
    <div class="agent-bar">
      <div class="agent-avatar" v-html="octoSvg"></div>
      <div class="agent-info">
        <div class="agent-name">Octop · 首席量化交易员</div>
        <div class="agent-sub">
          <span class="qd-dot" :class="props.health?.market?.online ? 'on' : 'off'" />
          行情 {{ props.health?.market?.online ? '在线' : '离线' }}
          <span class="qd-dot" :class="props.health?.trader?.online ? 'on' : 'off'" style="margin-left:10px" />
          交易通道 {{ props.health?.trader?.online ? '在线' : '离线' }}
          <span v-if="props.health?.risk?.dry_run" class="dry-badge">DRY-RUN</span>
        </div>
      </div>
      <div style="display:flex;align-items:center;gap:6px;flex-shrink:0">
        <span style="font-size:12px;opacity:.75">执行通道</span>
        <el-select v-model="channel" size="small" style="width:180px">
          <el-option label="guling 通道（中继）" value="guling" />
          <el-option
            :label="channelHardBlocked('fqgate') ? 'FQGate 直连 · 不可用' : (isPreviewOnly('fqgate') ? 'FQGate 直连 · 仅预演' : 'FQGate 直连')"
            value="fqgate"
            :disabled="channelHardBlocked('fqgate')"
          />
        </el-select>
        <el-button size="small" :loading="channelLoading" @click="loadChannelStatus">刷新</el-button>
      </div>
    </div>

    <!-- 通道启用前置：不藏原因（探测失败也如实说） -->
    <div v-if="channelStatusError || blockersOf('fqgate').length"
         style="padding:6px 18px;font-size:12px;color:#92400e;background:#fffbeb;border-bottom:1px solid #fde68a">
      {{ channelStatusError || `FQGate 启用前置：${blockersOf('fqgate').join('；')}` }}
    </div>

    <!-- 消息流 -->
    <div class="chat-stream">
      <div v-for="m in messages" :key="m.id" class="msg-row" :class="m.role">
        <template v-if="m.role === 'user'">
          <div class="bubble user">{{ m.text }}</div>
        </template>
        <template v-else>
          <div class="agent-avatar sm" v-html="octoSvg"></div>
          <div class="agent-msg">
            <div v-if="m.pending" class="typing">
              <svg class="octo-mini" viewBox="0 0 40 28" width="36" height="24">
                <defs>
                  <linearGradient id="miniOctoGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stop-color="#818cf8" />
                    <stop offset="100%" stop-color="#a78bfa" />
                  </linearGradient>
                </defs>
                <ellipse cx="20" cy="11" rx="11" ry="9" fill="url(#miniOctoGrad)"/>
                <path d="M10 19 C6 23 7 26 11 26" stroke="url(#miniOctoGrad)" stroke-width="3.5" fill="none" stroke-linecap="round">
                  <animate attributeName="d" values="M10 19 C6 23 7 26 11 26;M10 19 C8 22 9 26 12 25;M10 19 C6 23 7 26 11 26" dur="1s" repeatCount="indefinite"/>
                </path>
                <path d="M17 21 C15 25 16 27 19 27" stroke="url(#miniOctoGrad)" stroke-width="3.5" fill="none" stroke-linecap="round">
                  <animate attributeName="d" values="M17 21 C15 25 16 27 19 27;M17 21 C18 24 19 27 20 26;M17 21 C15 25 16 27 19 27" dur="1s" repeatCount="indefinite"/>
                </path>
                <path d="M24 21 C26 25 25 27 22 27" stroke="url(#miniOctoGrad)" stroke-width="3.5" fill="none" stroke-linecap="round">
                  <animate attributeName="d" values="M24 21 C26 25 25 27 22 27;M24 21 C22 24 21 27 20 26;M24 21 C26 25 25 27 22 27" dur="1s" repeatCount="indefinite"/>
                </path>
                <path d="M30 19 C34 23 33 26 29 26" stroke="url(#miniOctoGrad)" stroke-width="3.5" fill="none" stroke-linecap="round">
                  <animate attributeName="d" values="M30 19 C34 23 33 26 29 26;M30 19 C32 22 31 26 28 25;M30 19 C34 23 33 26 29 26" dur="1s" repeatCount="indefinite"/>
                </path>
                <circle cx="16" cy="10" r="1.6" fill="#fff"/>
                <circle cx="24" cy="10" r="1.6" fill="#fff"/>
              </svg>
              <span class="typing-bubble b1" />
              <span class="typing-bubble b2" />
              <span class="typing-bubble b3" />
            </div>
            <div v-else class="bubble agent">
              <div class="md" v-html="formatMarkdown(m.text || '')" />
            </div>

            <!-- 工具调用轨迹 -->
            <div v-if="m.toolCalls && m.toolCalls.length" class="tool-trace">
              <div class="tool-trace-head" @click="m.expandedTools = !m.expandedTools">
                <span class="tool-icon">⚙</span>
                调用了 {{ m.toolCalls.length }} 个工具
                <span class="expand-icon">{{ m.expandedTools ? '▾' : '▸' }}</span>
              </div>
              <div v-show="m.expandedTools" class="tool-list">
                <div v-for="(t, i) in m.toolCalls" :key="i" class="tool-item" :class="{ ok: t.ok, fail: !t.ok }">
                  <div class="tool-name">
                    <span class="tool-dot" :class="t.ok ? 'on' : 'off'" />
                    {{ t.name }}
                    <span class="tool-dur">{{ t.duration_ms }}ms</span>
                  </div>
                  <div class="tool-result">{{ t.result }}</div>
                </div>
              </div>
            </div>

            <!-- 建议卡片 -->
            <div v-if="m.adviceCard" class="advice-card" :class="m.adviceCard.status">
              <div class="advice-title">
                <span :class="m.adviceCard.side === 'buy' ? 'buy' : 'sell'">
                  {{ m.adviceCard.side === 'buy' ? '买入' : '卖出' }}
                </span>
                {{ m.adviceCard.symbol }}
              </div>
              <div class="advice-grid">
                <div><span class="k">数量</span><span class="v">{{ m.adviceCard.qty }} 股</span></div>
                <div><span class="k">限价</span><span class="v">{{ Number(m.adviceCard.price).toFixed(2) }}</span></div>
                <div><span class="k">金额</span><span class="v">¥{{ Number(m.adviceCard.amount).toLocaleString() }}</span></div>
                <div>
                  <span class="k">状态</span>
                  <el-tag size="small" :type="{
                    proposed: m.adviceCard.dry_run ? 'warning' : 'success',
                    executed: 'success', rejected: 'info', failed: 'danger',
                  }[m.adviceCard.status] || 'info'">
                    {{ { proposed: (m.adviceCard.dry_run ? 'DRY-RUN 待确认' : '待确认执行'),
                         executed: '已执行', rejected: '已拒绝', failed: '失败' }[m.adviceCard.status] }}
                  </el-tag>
                </div>
              </div>
              <div v-if="m.adviceCard.status === 'proposed'" class="advice-actions">
                <span style="align-self:center;font-size:12px;color:#64748b">执行通道：{{ channelName }}</span>
                <el-button type="primary" size="small" :loading="cardBusy === m.adviceCard.advice_id"
                           @click="confirmAdvice(m)">确认执行</el-button>
                <el-button size="small" :loading="cardBusy === m.adviceCard.advice_id"
                           @click="rejectAdvice(m)">拒绝</el-button>
              </div>
              <div v-else-if="m.adviceCard.status === 'executed' && m.adviceCard.order_result" class="advice-result">
                <el-icon><CircleCheckFilled /></el-icon>
                订单已提交，委托号：{{ m.adviceCard.order_result.data?.entrust_no || m.adviceCard.order_result.data?.client_order_id || '—' }}
              </div>
            </div>
          </div>
        </template>
      </div>
    </div>

    <!-- 快捷指令 -->
    <div class="quick-bar">
      <el-button v-for="p in quickPrompts" :key="p.label" size="small"
                 class="quick-btn" @click="useQuick(p)" :disabled="sending">
        <span>{{ p.icon }}</span> {{ p.label }}
      </el-button>
    </div>

    <!-- 输入框 -->
    <div class="input-bar">
      <el-input
        ref="inputRef" v-model="input" type="textarea" :rows="2"
        placeholder="说点什么……例如：买入 600000 1000 股"
        @keydown.ctrl.enter="send()" resize="none" />
      <el-button type="primary" @click="send()" :loading="sending" :disabled="!input.trim()">
        发送
      </el-button>
    </div>
  </div>
</template>

<style scoped>
.chat-page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 49px);
  background: linear-gradient(180deg, #f5f3ff 0%, #eef2ff 100%);
}

/* Agent 身份条 */
.agent-bar {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 18px;
  background: linear-gradient(135deg, #0f172a, #1e293b);
  color: #e5e7eb;
}
.agent-avatar {
  width: 40px; height: 40px; border-radius: 12px;
  background: radial-gradient(circle at 30% 25%, #1e293b, #0f172a);
  display: flex; align-items: center; justify-content: center;
  flex-shrink: 0;
  box-shadow: 0 2px 8px rgba(99,102,241,.35), inset 0 0 0 1px rgba(129,140,248,.25);
}
.agent-avatar :deep(svg) { display: block; }
.agent-avatar.sm { width: 28px; height: 28px; border-radius: 8px; box-shadow: 0 1px 4px rgba(99,102,241,.3); }
.agent-info { flex: 1; min-width: 0; }
.agent-name { font-size: 14px; font-weight: 600; }
.agent-sub { font-size: 12px; color: #9ca3af; margin-top: 2px; display: flex; align-items: center; }
.qd-dot { width: 7px; height: 7px; border-radius: 50%; display: inline-block; margin-right: 5px; }
.qd-dot.on { background: #10b981; }
.qd-dot.off { background: #ef4444; }
.dry-badge {
  margin-left: 10px; padding: 1px 7px; border-radius: 4px;
  font-size: 10px; font-weight: 600; background: #fef3c7; color: #92400e;
}

/* 消息流 */
.chat-stream {
  flex: 1;
  overflow-y: auto;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.msg-row { display: flex; gap: 8px; max-width: 100%; }
.msg-row.user { justify-content: flex-end; }
.msg-row.agent { align-items: flex-start; }

.bubble {
  padding: 10px 14px;
  border-radius: 12px;
  font-size: 14px;
  line-height: 1.6;
  word-break: break-word;
}
.bubble.user {
  background: #6366f1;
  color: #fff;
  border-bottom-right-radius: 4px;
  max-width: 70%;
}
.bubble.agent {
  background: linear-gradient(180deg, #ffffff, #fafaff);
  border: 1px solid #e0e7ff;
  border-bottom-left-radius: 4px;
  max-width: 780px;
  box-shadow: 0 1px 3px rgba(99,102,241,.08);
  position: relative;
}
/* 气泡左下角触手装饰 */
.bubble.agent::after {
  content: '';
  position: absolute;
  left: -6px; bottom: 6px;
  width: 12px; height: 12px;
  border-bottom: 2px solid #c7d2fe;
  border-radius: 0 0 0 100%;
  transform: rotate(-10deg);
}
.agent-msg { display: flex; flex-direction: column; gap: 8px; min-width: 0; }

/* Markdown 轻量渲染 */
.md :deep(h2) { font-size: 15px; margin: 4px 0 8px; }
.md :deep(h3) { font-size: 14px; margin: 4px 0 6px; }
.md :deep(li) { margin-left: 16px; }
.md :deep(strong) { color: #1e293b; }

/* 打字动画：游动小章鱼 + 上升气泡 */
.typing { display: flex; align-items: center; gap: 6px; padding: 6px 4px; }
.octo-mini { animation: bob 1.2s ease-in-out infinite; }
@keyframes bob { 0%,100% { transform: translateY(0); } 50% { transform: translateY(-3px); } }
.typing-bubble {
  width: 6px; height: 6px; border-radius: 50%;
  background: radial-gradient(circle at 30% 30%, #c7d2fe, #a5b4fc);
  opacity: 0;
  animation: rise 1.6s ease-in infinite;
}
.typing-bubble.b1 { animation-delay: 0s; }
.typing-bubble.b2 { animation-delay: .35s; }
.typing-bubble.b3 { animation-delay: .7s; }
@keyframes rise {
  0% { opacity: 0; transform: translateY(8px) scale(.6); }
  30% { opacity: .8; }
  100% { opacity: 0; transform: translateY(-14px) scale(1); }
}

/* 工具调用轨迹 */
.tool-trace {
  background: #f8fafc;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  max-width: 780px;
  overflow: hidden;
}
.tool-trace-head {
  padding: 8px 12px;
  font-size: 12px;
  color: #6b7280;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 6px;
  user-select: none;
}
.tool-trace-head:hover { background: #f1f5f9; }
.tool-icon { color: #6366f1; }
.expand-icon { margin-left: auto; }
.tool-list { padding: 0 12px 8px; display: flex; flex-direction: column; gap: 6px; }
.tool-item {
  background: #fff;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  padding: 6px 10px;
  font-size: 12px;
}
.tool-item.fail { border-color: #fecaca; background: #fef2f2; }
.tool-name {
  font-family: 'Cascadia Mono', Consolas, monospace;
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 6px;
}
.tool-name.ok { color: #10b981; }
.tool-name.fail { color: #ef4444; }
.tool-dot { width: 6px; height: 6px; border-radius: 50%; }
.tool-dot.on { background: #10b981; }
.tool-dot.off { background: #ef4444; }
.tool-dur { color: #9ca3af; font-weight: 400; margin-left: auto; }
.tool-result { color: #475569; margin-top: 3px; word-break: break-all; }

/* 建议卡片 */
.advice-card {
  background: #fff;
  border: 1px solid #e5e7eb;
  border-left: 4px solid #6366f1;
  border-radius: 8px;
  padding: 12px 14px;
  max-width: 780px;
}
.advice-title {
  font-size: 15px;
  font-weight: 600;
  margin-bottom: 8px;
}
.advice-title .buy { color: #ef4444; margin-right: 8px; }
.advice-title .sell { color: #10b981; margin-right: 8px; }
.advice-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px 16px;
  font-size: 13px;
}
.advice-grid .k { color: #6b7280; margin-right: 8px; }
.advice-grid .v { font-weight: 600; }
.advice-actions { margin-top: 10px; display: flex; gap: 8px; }
.advice-result {
  margin-top: 10px; padding: 8px 12px; border-radius: 6px;
  background: #f0fdf4; border: 1px solid #bbf7d0;
  font-size: 13px; color: #15803d;
  display: flex; align-items: center; gap: 6px;
}
.advice-card.rejected { border-left-color: #9ca3af; opacity: .7; }
.advice-card.failed { border-left-color: #ef4444; }

/* 快捷指令 —— 章鱼海洋配色 */
.quick-bar {
  padding: 8px 18px;
  background: linear-gradient(180deg, #ffffff, #f5f3ff);
  border-top: 1px solid #ede9fe;
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.quick-btn {
  border-radius: 16px;
  background: #fff;
  border: 1px solid #ddd6fe;
  color: #6d28d9;
}
.quick-btn:hover {
  background: linear-gradient(135deg, #ede9fe, #ddd6fe);
  border-color: #a78bfa;
  color: #5b21b6;
}
.quick-btn :deep(span) { filter: hue-rotate(-10deg); }

/* 输入框 */
.input-bar {
  padding: 10px 18px 14px;
  background: #fff;
  border-top: 1px solid #e5e7eb;
  display: flex;
  gap: 10px;
  align-items: flex-end;
}
.input-bar :deep(.el-textarea) { flex: 1; }
</style>
