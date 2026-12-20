<!--
  对话优先工作台（docs/demo/新手友好重构/02-对话优先工作台.html 落地）

  设计要点：主区只有对话，用户用大白话问；需要拍板的事不在页面里到处铺，统一收进右栏
  「等你拍板」。左栏四个入口（对话/策略/回测/复盘）做成顶部 pill，避免和客户端主壳的
  六区导航叠成双竖导航。
-->
<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  getLocalPaperSummaryTyped,
  listLocalAdvice,
  decideLocalAdvice,
  type LocalAdvice,
  type LocalPaperSummary
} from '@/api/modules/local'
import { useAgentChat } from '@/composables/useAgentChat'
import { useChatStore } from '@/stores/chat'
import MessageFidelity from '@/components/agent/MessageFidelity.vue'

const router = useRouter()
const chat = useAgentChat()
const chatStore = useChatStore()
// 这一页本身就是"对话优先"，主壳右侧的悬浮策略智能体再开一份会变成双聊天，
// 进页面时收起来；用户随时可以从右上角重新打开。
chatStore.setDocked(false)

const paper = ref<LocalPaperSummary | null>(null)
const advices = ref<LocalAdvice[]>([])
const actingId = ref('')
/** 消息区滚动容器（useAgentChat 内部的 ref 绑不到模板，这里自己维护） */
const listEl = ref<HTMLElement | null>(null)

watch(
  () => chat.messages.length,
  async () => {
    await nextTick()
    listEl.value?.scrollTo({ top: listEl.value.scrollHeight, behavior: 'smooth' })
  }
)

const tabs = [
  { label: '对话', path: '/standalone/chat-desk' },
  { label: '策略', path: '/agent/strategy' },
  { label: '回测', path: '/agent/backtest' },
  { label: '复盘', path: '/agent/ledger' },
]

const quickPrompts = [
  { label: '写一个均线策略', prompt: '用 sma_cross 模板写一个 5 日上穿 20 日买入的策略，说明参数含义' },
  { label: '检查我的持仓风险', prompt: '帮我检查当前模拟盘持仓的风险，指出占比偏高的标的' },
  { label: '解释今天的信号', prompt: '解释今天我的策略触发了哪些买卖信号，原因是什么' },
  { label: '优化回测参数', prompt: '把最近一次回测的参数调优：提高夏普、压低最大回撤' }
]

function money(v: number | null | undefined): string {
  const n = typeof v === 'number' && Number.isFinite(v) ? v : 0
  return n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

const accountRows = computed(() => {
  const p = paper.value
  const positions = p?.positions ?? {}
  return [
    { label: '模拟资金', value: `${money(p?.cash)} 元` },
    { label: '持仓只数', value: `${Object.keys(positions).length} 只` },
    { label: '成交笔数', value: `${p?.trades ?? 0} 笔` },
    { label: '待你确认', value: `${advices.value.length} 条` }
  ]
})

const hasMessages = computed(() => chat.messages.length > 0)
const paperError = ref('')
const advicesError = ref('')
const actionError = ref('')

function sideErrText(e: unknown, fallback: string) {
  const anyErr = e as { response?: { data?: { msg?: string } }; message?: string } | null
  return anyErr?.response?.data?.msg || anyErr?.message || fallback
}

async function loadSide() {
  paperError.value = ''
  try {
    paper.value = await getLocalPaperSummaryTyped()
  } catch (e: unknown) {
    paper.value = null
    paperError.value = sideErrText(e, '账户数据读取失败')
  }
  advicesError.value = ''
  try {
    advices.value = (await listLocalAdvice({ status: 'proposed' })).items ?? []
  } catch (e: unknown) {
    advices.value = []
    advicesError.value = sideErrText(e, '待拍板事项读取失败')
  }
}

onMounted(() => {
  void loadSide()
})

function go(path: string) {
  router.push(path).catch(() => {})
}

function askDailyBriefing() {
  chat.sendQuickPrompt('用大白话播报一下我今天的模拟账户：先讲结论，再说理由')
}

/** 同意执行：真实执行要 PIN 确认，落到工作台的确认弹层（那里才有 nonce + PIN 的二次确认） */
function acceptAdvice(a: LocalAdvice) {
  go(`/workbench?advice=${encodeURIComponent(a.id)}`)
}

/** 再想想：直接落拒绝原因码，台账里留痕（reject 不需要 nonce/pin） */
async function dismissAdvice(a: LocalAdvice) {
  if (actingId.value) return
  actingId.value = a.id
  actionError.value = ''
  try {
    await decideLocalAdvice(a.id, 'reject', 'disagree_logic')
    advices.value = advices.value.filter((x) => x.id !== a.id)
  } catch (e: unknown) {
    actionError.value = `驳回归档失败：${sideErrText(e, '请求失败')}`
  } finally {
    actingId.value = ''
  }
}

function sideOf(a: LocalAdvice) {
  return a.side === 'sell' ? '卖出' : '买入'
}
</script>

<template>
  <div class="bk-scope desk-page">
    <div class="desk-inner">
      <div class="desk-tabs">
        <button
          v-for="(t, i) in tabs"
          :key="t.path"
          class="tab"
          :class="{ on: i === 0 }"
          @click="i > 0 && go(t.path)"
        >
          {{ t.label }}
        </button>
        <span class="desk-mode">模拟盘 · 本机数据</span>
        <button class="bk-btn ghost sm" @click="go('/standalone')">回看板</button>
      </div>

      <div class="desk-main">
        <!-- 对话主区 -->
        <section class="chat-col">
          <div class="chat-head">
            <div>
              <h2>策略助手</h2>
              <p>直接用大白话问就行：它会先讲结论，再说明理由；需要你拍板的事会列在右边。</p>
            </div>
            <!-- 这一页收起了悬浮策略智能体，所以模型配置入口要放在这里，否则没配模型时用户无处可去 -->
            <button class="bk-btn ghost sm" @click="go('/agent/settings')">模型设置</button>
          </div>

          <div v-if="!hasMessages" class="chat-empty">
            <p class="ce-title">今天先问一句就行</p>
            <p class="ce-sub">
              它会读你的模拟账户和本机策略，先用结论回答，再解释原因。下面任选一句试：
            </p>
            <button class="bk-btn" @click="askDailyBriefing">让 AI 读一遍今天的账户</button>
          </div>

          <div v-else ref="listEl" class="chat-scroll">
            <div
              v-for="(m, idx) in chat.messages"
              :key="idx"
              class="msg"
              :class="m.role === 'user' ? 'user' : 'ai'"
            >
              <div class="avatar">{{ m.role === 'user' ? '我' : m.role === 'tool' ? '⚙' : 'AI' }}</div>
              <div class="bubble" :class="{ tool: m.role === 'tool' }">
                <!-- 工具调用：一行结论 + 可选「详情」，原始 JSON 不再直接铺在对话里 -->
                <template v-if="m.role === 'tool'">
                  <div class="bubble-text plain">{{ m.content }}</div>
                  <details v-if="m.toolDetail" class="tool-more">
                    <summary>详情</summary>
                    <pre>{{ m.toolDetail }}</pre>
                  </details>
                </template>
                <template v-else>
                  <div
                    v-if="m.role !== 'user'"
                    class="bubble-text"
                    v-html="
                      chat.renderMessage(
                        m.displayContent || m.content || (m.streaming ? '思考中…' : '')
                      )
                    "
                  />
                  <div v-else class="bubble-text plain">{{ m.content }}</div>
                </template>
                <MessageFidelity
                  v-if="m.role === 'assistant' && m.fidelity && !m.streaming"
                  :total="m.fidelity.total"
                  :unmatched="m.fidelity.unmatched"
                  :issues="m.fidelity.issues"
                />
                <span v-if="m.streaming" class="caret">▋</span>
              </div>
            </div>
          </div>

          <div class="composer">
            <div class="chips">
              <button
                v-for="p in quickPrompts"
                :key="p.label"
                class="chip"
                :disabled="chatStore.loading"
                @click="chat.sendQuickPrompt(p.prompt)"
              >
                {{ p.label }}
              </button>
            </div>
            <div class="input-row">
              <input
                v-model="chat.input.value"
                type="text"
                placeholder="问问账户、策略或今天的信号…"
                @keydown.enter.prevent="chat.sendMessage()"
              />
              <button class="send" :disabled="!chat.canSend.value" @click="chat.sendMessage()">
                {{ chatStore.loading ? '生成中' : '发送' }}
              </button>
            </div>
          </div>
        </section>

        <!-- 右栏 -->
        <aside class="side-right">
          <div class="bk-card panel">
            <h3>等你拍板 <span class="count">{{ advices.length }}</span></h3>
            <div v-if="advicesError" class="panel-error">
              <span>待拍板事项读取失败：{{ advicesError }}</span>
              <button class="bk-btn ghost sm" @click="loadSide">重试</button>
            </div>
            <template v-else>
              <div v-if="!advices.length" class="panel-empty">暂时没有需要你拍板的事。</div>
              <div v-for="a in advices" :key="a.id" class="queue-item">
              <div class="qi-top">
                <span class="qi-name">{{ a.symbol }}</span>
                <span class="qi-dir" :class="a.side">{{ sideOf(a) }}</span>
              </div>
              <div class="qi-meta bk-mono">
                {{ a.qty }} 股<template v-if="a.price_ref != null"> · ¥{{ money(a.price_ref) }}</template>
              </div>
              <div v-if="a.thesis" class="qi-reason">{{ a.thesis }}</div>
              <div class="qi-actions">
                <button class="bk-btn primary sm" @click="acceptAdvice(a)">同意</button>
                <button class="bk-btn ghost sm" :disabled="actingId === a.id" @click="dismissAdvice(a)">
                  {{ actingId === a.id ? '处理中…' : '再想想' }}
                </button>
              </div>
              </div>
            </template>
            <div v-if="actionError" class="panel-error">
              <span>{{ actionError }}</span>
            </div>
            <p v-if="!advicesError && advices.length" class="panel-note">
              同意会跳到工作台，先输确认 PIN 再记账，这里不会直接成交。
            </p>
          </div>

          <div class="bk-card panel">
            <h3>账户一览</h3>
            <div v-if="paperError" class="panel-error">
              <span>账户数据读取失败：{{ paperError }}</span>
              <button class="bk-btn ghost sm" @click="loadSide">重试</button>
            </div>
            <template v-else>
              <div v-for="r in accountRows" :key="r.label" class="acc-row">
                <span>{{ r.label }}</span><b class="bk-mono">{{ r.value }}</b>
              </div>
            </template>
          </div>
        </aside>
      </div>
    </div>
  </div>
</template>

<style scoped>
.desk-page {
  padding: 18px 20px 28px;
  min-height: 100%;
  display: flex;
  flex-direction: column;
}
.desk-inner {
  flex: 1;
  max-width: 1180px;
  width: 100%;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.desk-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--kk-border);
  flex-wrap: wrap;
}
.tab {
  font-family: inherit;
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
  background: transparent;
  border: 1px solid transparent;
  border-radius: var(--kk-radius-pill);
  padding: 6px 14px;
  cursor: pointer;
}
.tab.on {
  color: var(--kk-brand);
  border-color: var(--kk-a-brand-340);
  background: var(--kk-a-brand-120);
}
.tab:hover {
  color: var(--kk-text-primary);
}
.desk-mode {
  margin-left: auto;
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-tertiary);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-pill);
  padding: 3px 10px;
}
.desk-main {
  flex: 1;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 16px;
  padding-top: 14px;
  min-height: 0;
}
@media (max-width: 1080px) {
  .desk-main {
    grid-template-columns: minmax(0, 1fr);
  }
  .side-right {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }
}
/* 对话主区 */
.chat-col {
  display: flex;
  flex-direction: column;
  min-height: 0;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-panel);
  overflow: hidden;
}
.chat-head {
  padding: 16px 20px 12px;
  border-bottom: 1px solid var(--kk-border);
  display: flex;
  align-items: flex-start;
  gap: 14px;
}
.chat-head .bk-btn {
  margin-left: auto;
  flex: none;
}
.chat-head h2 {
  margin: 0 0 4px;
  font-size: var(--kk-font-size-lg);
  color: var(--kk-text-primary);
}
.chat-head p {
  margin: 0;
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
}
.chat-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  gap: 10px;
  padding: 28px 26px;
  min-height: 240px;
}
.ce-title {
  margin: 0;
  font-size: var(--kk-font-size-md);
  color: var(--kk-text-primary);
}
.ce-sub {
  margin: 0;
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
  max-width: 520px;
}
.chat-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 18px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 0;
}
.msg {
  display: flex;
  gap: 10px;
  max-width: 82%;
}
.msg.user {
  align-self: flex-end;
  flex-direction: row-reverse;
}
.avatar {
  width: 28px;
  height: 28px;
  border-radius: var(--kk-radius-sm);
  display: grid;
  place-items: center;
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-dense-xs);
  flex: none;
  border: 1px solid var(--kk-border);
  color: var(--kk-text-secondary);
}
.msg.ai .avatar {
  color: var(--kk-brand);
  border-color: var(--kk-a-brand-340);
  background: var(--kk-a-brand-120);
}
.bubble {
  background: var(--kk-bg-hover);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  padding: 10px 14px;
  font-size: var(--kk-font-size-body);
  line-height: 1.7;
  color: var(--kk-text-primary);
  min-width: 0;
  word-break: break-word;
}
.msg.user .bubble {
  border-color: var(--kk-a-brand-340);
  background: var(--kk-a-brand-120);
}
.bubble-text.plain {
  white-space: pre-wrap;
}
/* 工具调用条：灰一点、虚线边框，和 AI 正文明确分开，避免被误读成"回答" */
.bubble.tool {
  border-style: dashed;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  opacity: 0.9;
}
.bubble .tool-more {
  margin-top: 2px;

  summary {
    cursor: pointer;
    font-size: var(--kk-font-size-xs);
    opacity: 0.65;
    user-select: none;
  }

  pre {
    margin: 4px 0 0;
    padding: 6px 8px;
    max-height: 220px;
    overflow: auto;
    border-radius: var(--kk-radius-control);
    border: 1px solid var(--kk-border);
    background: var(--kk-bg-hover);
    font-size: var(--kk-font-size-xs);
    line-height: 1.5;
    white-space: pre-wrap;
    word-break: break-all;
  }
}
.caret {
  color: var(--kk-brand);
  animation: blink 1s steps(2) infinite;
}
@keyframes blink {
  50% {
    opacity: 0.25;
  }
}
.composer {
  border-top: 1px solid var(--kk-border);
  padding: 12px 16px 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.chips {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.chip {
  font-family: inherit;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  background: var(--kk-bg-hover);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-pill);
  padding: 6px 12px;
  cursor: pointer;
}
.chip:hover {
  color: var(--kk-text-primary);
  border-color: var(--kk-border);
}
.chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.input-row {
  display: flex;
  gap: 10px;
}
.input-row input {
  flex: 1;
  background: var(--kk-bg-content);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-card-sm);
  color: var(--kk-text-primary);
  padding: 11px 14px;
  font-size: var(--kk-font-size-dense-lg);
  font-family: inherit;
  outline: none;
}
.input-row input:focus {
  border-color: var(--kk-a-brand-340);
}
.input-row input::placeholder {
  color: var(--kk-text-tertiary);
}
.send {
  font-family: inherit;
  font-size: var(--kk-font-size-dense-lg);
  min-width: 96px;
  border-radius: var(--kk-radius-card-sm);
  border: 1px solid var(--kk-brand);
  background: var(--kk-brand);
  color: var(--kk-text-on-primary);
  font-weight: 600;
  cursor: pointer;
}
.send:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}
/* 右栏 */
.side-right {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
  overflow-y: auto;
}
.panel {
  padding: 14px 16px;
}
.panel h3 {
  margin: 0 0 10px;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
  display: flex;
  align-items: center;
  gap: 8px;
}
.count {
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-xs);
  color: var(--kk-brand);
  border: 1px solid var(--kk-a-brand-340);
  border-radius: var(--kk-radius-pill);
  padding: 0 7px;
}
.panel-empty {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}
.panel-error {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-warning);
  margin-bottom: 8px;
}
.queue-item {
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-card-sm);
  padding: 10px 12px;
  margin-bottom: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  background: var(--kk-bg-content);
}
.qi-top {
  display: flex;
  align-items: center;
  gap: 8px;
}
.qi-name {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
  font-weight: 600;
}
.qi-dir {
  font-size: var(--kk-font-size-dense-xs);
  border-radius: var(--kk-radius-xs);
  padding: 0 5px;
  border: 1px solid var(--kk-border);
  color: var(--kk-text-secondary);
}
.qi-dir.sell {
  color: var(--kk-price-down);
  border-color: var(--kk-a-green2-350);
}
.qi-dir.buy {
  color: var(--kk-price-up);
  border-color: var(--kk-a-red-350);
}
.qi-meta {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-secondary);
}
.qi-reason {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-tertiary);
  line-height: 1.55;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.qi-actions {
  display: flex;
  gap: 8px;
  margin-top: 2px;
}
.panel-note {
  margin: 4px 0 0;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-tertiary);
  line-height: 1.5;
}
.acc-row {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 0;
  border-bottom: 1px solid var(--kk-border);
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}
.acc-row:last-child {
  border-bottom: 0;
}
.acc-row b {
  color: var(--kk-text-primary);
  font-weight: 500;
}
</style>
