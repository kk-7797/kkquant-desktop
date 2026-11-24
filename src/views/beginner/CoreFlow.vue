<!--
  核心链路（docs/demo/新手友好重构/04-核心链路-环境配置与策略回测.html 落地）

  demo 04 本身是 7 个视图（环境 → 编辑 → 回测 → 账户 → 启动 → 监控 → 策略库）。
  这套功能客户端里已经分别存在（设置/策略/回测/模拟盘），缺的是「把链路串起来、告诉新手
  现在走到第几步、下一步点哪」。所以这一页做成链路视图：每一步读真实状态，用同一个按钮
  跳进既有页面，绝不另造一套表单去改真实账户。
-->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  getLocalHealth,
  listLocalBacktestStrategies,
  getLocalPaperSummaryTyped,
  type LocalHealth,
  type LocalPaperSummary
} from '@/api/modules/local'
import { useAgentModelStore } from '@/stores/agent'

const router = useRouter()
const models = useAgentModelStore()

const health = ref<LocalHealth | null>(null)
const paper = ref<LocalPaperSummary | null>(null)
const strategies = ref<string[]>([])
const loading = ref(true)

onMounted(async () => {
  const results = await Promise.allSettled([getLocalHealth(), getLocalPaperSummaryTyped(), listLocalBacktestStrategies()])
  const [h, p, s] = results
  if (h.status === 'fulfilled') health.value = h.value
  if (p.status === 'fulfilled') paper.value = p.value
  if (s.status === 'fulfilled') strategies.value = s.value.strategies ?? []
  loading.value = false
})

function money(v: number | null | undefined): string {
  const n = typeof v === 'number' && Number.isFinite(v) ? v : 0
  return n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

const engineOk = computed(() => !!health.value?.ok)
const marketOk = computed(() => health.value?.market?.online === true)
const modelOk = computed(() => models.standaloneReady)
const envReady = computed(() => engineOk.value && marketOk.value)

const holdingCount = computed(() => Object.keys(paper.value?.positions ?? {}).length)
const runningSessions = computed(() => health.value?.trader?.sessions?.length ?? 0)

interface StepCard {
  key: string
  title: string
  plain: string
  checks: { label: string; ok: boolean; sub?: string }[]
  action: string
  path: string
  done: boolean
  blockedTip?: string
}

const steps = computed<StepCard[]>(() => [
  {
    key: 'env',
    title: '1 · 检查运行环境',
    plain:
      '本机引擎负责跑策略和回测，行情负责给价格。两项都就绪再往下走，缺一项就先修，不要在坏环境里写策略。',
    checks: [
      { label: '本机引擎（127.0.0.1:18788）', ok: engineOk.value, sub: engineOk.value ? '引擎健康' : '未连接，去设置页检查' },
      { label: '行情连接', ok: marketOk.value, sub: marketOk.value ? '已连接' : health.value?.market?.error || '离线，只能用本机账本数据' },
      { label: 'AI 模型', ok: modelOk.value, sub: modelOk.value ? '已配置可用模型' : '未配置：写策略可以手动填，对话能力会受限' }
    ],
    action: '打开环境设置',
    path: '/agent/settings',
    done: envReady.value
  },
  {
    key: 'strategy',
    title: '2 · 写一个策略',
    plain:
      '用一句话说清你的想法（均线、突破、回撤止损都行），AI 会生成一份可以用沙箱校验的代码；也可以直接从模板改参数。',
    checks: [
      { label: '策略库里已有策略', ok: strategies.value.length > 0, sub: `${strategies.value.length} 个` },
      { label: '策略通过沙箱校验后才能回测', ok: strategies.value.length > 0, sub: '形状/参数错误会在保存前拦下' }
    ],
    action: strategies.value.length ? '打开策略库' : '去写第一个策略',
    path: '/agent/strategy',
    done: strategies.value.length > 0
  },
  {
    key: 'backtest',
    title: '3 · 用历史行情检验',
    plain:
      '回测是用过去的行情检验策略，不代表未来收益。先看最大回撤和夏普，比只看收益曲线更有意义。',
    checks: [
      { label: '有可回测的策略', ok: strategies.value.length > 0, sub: strategies.value.length ? '可以选一个跑' : '先完成第 2 步' },
      { label: '回测结果会带白话解读', ok: true, sub: '跑完可直接问 AI「这个结果说明什么」' }
    ],
    action: '去跑回测',
    path: '/agent/backtest',
    done: strategies.value.length > 0,
    blockedTip: strategies.value.length ? '' : '还没有策略，先完成第 2 步'
  },
  {
    key: 'account',
    title: '4 · 准备账户',
    plain:
      '模拟盘和实盘分开管：模拟盘用虚拟资金记账，确认不扣真钱；实盘需要在线模式并单独确认渠道。',
    checks: [
      { label: '模拟盘已开户', ok: (paper.value?.initial_cash ?? 0) > 0, sub: `初始资金 ${money(paper.value?.initial_cash)} 元` },
      { label: '当前持仓', ok: true, sub: `${holdingCount.value} 只 · 可用 ${money(paper.value?.cash)} 元` }
    ],
    action: '打开模拟盘',
    path: '/agent/paper',
    done: (paper.value?.initial_cash ?? 0) > 0
  },
  {
    key: 'run',
    title: '5 · 启动运行',
    plain:
      '启动前确认：账户是模拟盘、单笔建议不超过上限、行情在线。运行起来以后，建议会出现在「等你拍板」里，不会自己下单。',
    checks: [
      { label: '运行实例', ok: runningSessions.value > 0, sub: runningSessions.value > 0 ? `${runningSessions.value} 个在跑` : '还没有启动' },
      { label: '实盘渠道', ok: false, sub: '在线模式 + 单独确认后才开放（本机模式不接真实资金）' }
    ],
    action: '去处理待确认建议',
    path: '/standalone/chat-desk',
    done: runningSessions.value > 0,
    blockedTip: envReady.value ? '' : '环境没就绪，启动前先回第 1 步'
  }
])

const completed = computed(() => steps.value.filter((s) => s.done).length)

function go(path: string) {
  router.push(path).catch(() => {})
}
</script>

<template>
  <div class="bk-scope flow-page">
    <div class="flow-inner">
      <div class="flow-head">
        <div>
          <h2>核心链路：环境 → 策略 → 回测 → 账户 → 运行</h2>
          <p>同一个页面看完整条链路；每一步都读本机真实状态，点按钮直接进对应功能，不重复填表。</p>
        </div>
        <div class="flow-progress">
          <span class="fp-num">{{ completed }} / {{ steps.length }}</span>
          <span class="fp-label">步已完成</span>
        </div>
      </div>

      <div class="bk-chips flow-chips">
        <span class="bk-chip" :class="{ warn: !engineOk }"><i />{{ engineOk ? '引擎已连接' : '引擎未连接' }}</span>
        <span class="bk-chip" :class="{ warn: !marketOk }"><i />{{ marketOk ? '行情在线' : '行情离线' }}</span>
        <span class="bk-chip" :class="{ warn: !modelOk }"><i />{{ modelOk ? '模型可用' : '模型未配置' }}</span>
        <span class="bk-chip"><i />{{ strategies.length }} 个策略 · {{ holdingCount }} 只持仓</span>
      </div>

      <div class="step-list">
        <div v-for="s in steps" :key="s.key" class="step-card" :class="{ done: s.done }">
          <div class="sc-head">
            <span class="sc-title">{{ s.title }}</span>
            <span class="sc-state" :class="s.done ? 'ok' : 'pending'">{{ s.done ? '已完成' : '待完成' }}</span>
          </div>
          <p class="sc-plain">{{ s.plain }}</p>
          <div class="check-list">
            <div v-for="c in s.checks" :key="c.label" class="check-item" :class="{ ok: c.ok }">
              <span class="ci">{{ c.ok ? '✓' : '·' }}</span>
              <span class="ci-label">{{ c.label }}<span v-if="c.sub" class="ci-sub">{{ c.sub }}</span></span>
            </div>
          </div>
          <div class="sc-actions">
            <button class="bk-btn primary sm" @click="go(s.path)">{{ s.action }}</button>
            <span v-if="s.blockedTip" class="sc-blocked">{{ s.blockedTip }}</span>
          </div>
        </div>
      </div>

      <details class="bk-fold">
        <summary>
          <span class="acc-t"><b>启动前请确认</b><span>这四条是为了避免误操作，不是限制你</span></span>
          <span class="bk-chev">▾</span>
        </summary>
        <div class="bk-fold-body">
          <div class="set-row"><span>账户是模拟盘</span><b>模拟盘确认不扣真钱</b></div>
          <div class="set-row"><span>单笔建议上限</span><b>超出上限会被拦下，需要你自己调</b></div>
          <div class="set-row"><span>行情是否在线</span><b>离线时只显示本机账本，不会用旧价成交</b></div>
          <div class="set-row"><span>策略版本</span><b>启动用的就是当前版本，改版本要重新确认</b></div>
          <p class="fold-note">
            实盘下单需要在线模式、绑定交易渠道并输入确认 PIN；单机模式下这些入口是灰的，这是设计如此。
          </p>
        </div>
      </details>

      <div class="flow-footer">
        <button class="foot-item" @click="go('/standalone')">回看板</button>
        <button class="foot-item" @click="go('/agent/monitor')">策略监控</button>
        <button class="foot-item" @click="go('/agent/backtest')">回测</button>
        <button class="foot-item" @click="go('/agent/ledger')">复盘台账</button>
        <button class="foot-item accent" @click="go('/standalone/chat-desk')">对话优先工作台 →</button>
      </div>

      <p class="empty-hint">{{ loading ? '正在读取本机状态…' : '状态来自本机引擎实时查询；离线时部分检查项会显示为待完成。' }}</p>
    </div>
  </div>
</template>

<style scoped>
.flow-page {
  padding: 22px 24px 36px;
  min-height: 100%;
  overflow-y: auto;
}
.flow-inner {
  max-width: 900px;
  margin: 0 auto;
}
.flow-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}
.flow-head h2 {
  margin: 0 0 4px;
  font-size: 19px;
  color: var(--bk-text);
}
.flow-head p {
  margin: 0;
  font-size: 12.5px;
  color: var(--bk-muted);
  max-width: 620px;
}
.flow-progress {
  border: 1px solid var(--bk-accent-line);
  background: var(--bk-accent-soft);
  border-radius: 12px;
  padding: 8px 14px;
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.fp-num {
  font-family: var(--bk-mono);
  color: var(--bk-accent);
  font-size: 16px;
}
.fp-label {
  font-size: 11.5px;
  color: var(--bk-muted);
}
.flow-chips {
  margin-bottom: 16px;
}
.step-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.step-card {
  background: var(--bk-ink-1);
  border: 1px solid var(--bk-line);
  border-radius: 16px;
  padding: 16px 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.step-card.done {
  border-color: rgba(46, 158, 107, 0.28);
}
.sc-head {
  display: flex;
  align-items: center;
  gap: 10px;
}
.sc-title {
  font-size: 14.5px;
  color: var(--bk-text);
  font-weight: 600;
}
.sc-state {
  font-size: 11px;
  border-radius: 7px;
  padding: 1px 7px;
  border: 1px solid var(--bk-line-2);
  color: var(--bk-faint);
}
.sc-state.ok {
  color: var(--bk-down);
  border-color: rgba(46, 158, 107, 0.35);
}
.sc-plain {
  margin: 0;
  font-size: 12.5px;
  color: var(--bk-muted);
  line-height: 1.65;
}
.check-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  background: var(--bk-ink-3);
  border: 1px solid var(--bk-line);
  border-radius: 12px;
  padding: 10px 12px;
}
.check-item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-size: 12px;
  color: var(--bk-muted);
}
.check-item .ci {
  width: 14px;
  flex: none;
  color: var(--bk-faint);
  font-family: var(--bk-mono);
}
.check-item.ok .ci {
  color: var(--bk-down);
}
.ci-label {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: baseline;
}
.ci-sub {
  color: var(--bk-faint);
  font-size: 11.5px;
}
.sc-actions {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.sc-blocked {
  font-size: 11.5px;
  color: var(--bk-warn);
}
.acc-t {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.acc-t b {
  color: var(--bk-text);
}
.acc-t span {
  font-size: 11.5px;
  color: var(--bk-faint);
}
.set-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--bk-line);
  font-size: 12.5px;
  color: var(--bk-muted);
}
.set-row:last-of-type {
  border-bottom: 0;
}
.set-row b {
  color: var(--bk-text);
  font-weight: 500;
  text-align: right;
}
.fold-note {
  margin: 10px 0 0;
  font-size: 12px;
  color: var(--bk-faint);
  line-height: 1.6;
}
.flow-footer {
  margin-top: 22px;
  padding-top: 16px;
  border-top: 1px solid var(--bk-line);
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.foot-item {
  font-size: 12.5px;
  color: var(--bk-muted);
  border: 1px solid var(--bk-line);
  border-radius: 12px;
  padding: 9px 14px;
  background: transparent;
  cursor: pointer;
  font-family: inherit;
}
.foot-item:hover {
  color: var(--bk-text);
  border-color: var(--bk-line-2);
}
.foot-item.accent {
  color: var(--bk-accent);
  border-color: var(--bk-accent-line);
}
.empty-hint {
  margin-top: 16px;
  font-size: 12px;
  color: var(--bk-faint);
}
</style>
