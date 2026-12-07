<!--
  核心链路（docs/demo/新手友好重构/04-核心链路-环境配置与策略回测.html 落地）

  demo 04 本身是 7 个视图（环境 → 编辑 → 回测 → 账户 → 启动 → 监控 → 策略库）。
  这套功能客户端里已经分别存在（设置/策略/回测/模拟盘），缺的是「把链路串起来、告诉新手
  现在走到第几步、下一步点哪」。所以这一页做成链路视图：每一步读真实状态，用同一个按钮
  跳进既有页面，绝不另造一套表单去改真实账户。

  判定口径统一走 `useLifecycleSummary`（只读、草稿不算完成、失败不整体失败），
  本页只负责渲染与跳转。
-->
<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAgentModelStore } from '@/stores/agent'
import { useUserStore } from '@/stores/user'
import { useEngineStatus } from '@/composables/useEngineStatus'
import { useLifecycleSummary } from '@/composables/useLifecycleSummary'
import NextStepBar from '@/components/common/NextStepBar.vue'
import LiveGateCard from '@/components/quant/LiveGateCard.vue'
import type { PaperGateLike } from '@/utils/live-gate'
import {
  AGENT_ROUTES,
  STANDALONE_ROUTES,
  resolveLifecycleRoute,
  type LifecycleStepKey
} from '@/router/modules/quant'

const router = useRouter()
const models = useAgentModelStore()
const userStore = useUserStore()

/** 单机模式走本机页，在线模式走量化页：两套接口不能混用 */
const standalone = computed(() => userStore.isStandalone)

/** 复用模块级单例，不再另起轮询；同一份快照同时喂给组合式与本页状态条 */
const engine = useEngineStatus()
const trust = engine.trust
const lifecycle = useLifecycleSummary({ standalone: standalone.value, engine })
const { steps, completedCount, loading, strategies, paper, gateRaw, backtestWinRate } = lifecycle

const engineOk = computed(() => engine.health.value !== null)
const marketOk = computed(() => engine.health.value?.market?.online === true)
const modelOk = computed(() => models.standaloneReady)
const holdingCount = computed(() => Object.keys(paper.value?.positions ?? {}).length)

/** 五步全绿的下一步就是「转实盘」：门槛卡放在链路末尾，避免用户走到最后才被拒 */
const allDone = computed(() => steps.value.length > 0 && steps.value.every((s) => s.done))
const applyPath = computed(() => resolveLifecycleRoute('run', standalone.value))
const paperPath = computed(() => resolveLifecycleRoute('account', standalone.value))
const backtestPath = computed(() => resolveLifecycleRoute('backtest', standalone.value))

const ACTION_TEXT: Record<LifecycleStepKey, string> = {
  env: '打开环境设置',
  strategy: '打开策略管理',
  backtest: '去跑回测',
  account: '打开模拟盘',
  run: '去启动运行'
}

function actionText(step: { key: LifecycleStepKey; done: boolean }): string {
  return step.done ? '回看一眼' : ACTION_TEXT[step.key]
}

/** 下一步只提示，不代填表单、不写状态；关闭仅本次会话 */
const nextBarClosed = ref(false)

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
          <span class="fp-num">{{ completedCount }} / {{ steps.length }}</span>
          <span class="fp-label">步已完成</span>
        </div>
      </div>

      <NextStepBar :steps="steps" :closed="nextBarClosed" @close="nextBarClosed = true" />

      <div class="bk-chips flow-chips">
        <span class="bk-chip" :class="{ warn: !engineOk }"><i />{{ engineOk ? '引擎已连接' : '引擎未连接' }}</span>
        <span class="bk-chip" :class="{ warn: !marketOk }"><i />{{ marketOk ? '行情在线' : '行情离线' }}</span>
        <span class="bk-chip" :class="{ warn: !modelOk }"><i />{{ modelOk ? '模型可用' : '模型未配置' }}</span>
        <span class="bk-chip"><i />{{ strategies.length }} 个策略 · {{ holdingCount }} 只持仓</span>
      </div>

      <div class="step-list">
        <div v-for="(s, i) in steps" :key="s.key" class="step-card" :class="{ done: s.done }">
          <div class="sc-head">
            <span class="sc-title">{{ i + 1 }} · {{ s.title }}</span>
            <span class="sc-state" :class="s.done ? 'ok' : 'pending'">{{ s.done ? '已完成' : '待完成' }}</span>
          </div>
          <div class="check-list">
            <div v-for="c in s.checks" :key="c.label" class="check-item" :class="{ ok: c.ok }">
              <span class="ci">{{ c.ok ? '✓' : '·' }}</span>
              <span class="ci-label">{{ c.label }}<span v-if="c.detail" class="ci-sub">{{ c.detail }}</span></span>
            </div>
          </div>
          <div class="sc-actions">
            <button class="bk-btn primary sm" @click="go(s.next_path)">{{ actionText(s) }}</button>
            <span v-if="s.blocked_reason" class="sc-blocked">{{ s.blocked_reason }}</span>
          </div>
        </div>
      </div>

      <LiveGateCard
        v-if="allDone"
        class="flow-gate"
        :paper-gate="(gateRaw as PaperGateLike | null)"
        :trust="trust"
        :backtest-win-rate="backtestWinRate"
        @go-paper="go(paperPath)"
        @go-backtest="go(backtestPath)"
        @apply="go(applyPath)"
      />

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
        <button class="foot-item" @click="go(STANDALONE_ROUTES.home)">回看板</button>
        <button class="foot-item" @click="go(AGENT_ROUTES.monitor)">策略监控</button>
        <button class="foot-item" @click="go(AGENT_ROUTES.backtest)">回测</button>
        <button class="foot-item" @click="go(AGENT_ROUTES.ledger)">复盘台账</button>
        <button class="foot-item accent" @click="go(STANDALONE_ROUTES.chatDesk)">对话优先工作台 →</button>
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
  border-radius: var(--kk-radius-card-sm);
  padding: 8px 14px;
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.fp-num {
  font-family: var(--bk-mono);
  color: var(--bk-accent);
  font-size: var(--kk-font-size-lg);
}
.fp-label {
  font-size: 11.5px;
  color: var(--bk-muted);
}
.flow-next {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px dashed var(--bk-accent-line);
  border-radius: var(--kk-radius-card-sm);
  background: var(--bk-accent-soft);
}
.fn-label {
  font-size: var(--kk-font-size-sm);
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
  font-size: var(--kk-font-size-xs);
  border-radius: 7px;
  padding: 1px 7px;
  border: 1px solid var(--bk-line-2);
  color: var(--bk-faint);
}
.sc-state.ok {
  color: var(--bk-down);
  border-color: rgba(46, 158, 107, 0.35);
}
.check-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  background: var(--bk-ink-3);
  border: 1px solid var(--bk-line);
  border-radius: var(--kk-radius-card-sm);
  padding: 10px 12px;
}
.check-item {
  display: flex;
  align-items: baseline;
  gap: 8px;
  font-size: var(--kk-font-size-sm);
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
  font-size: var(--kk-font-size-sm);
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
  border-radius: var(--kk-radius-card-sm);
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
  font-size: var(--kk-font-size-sm);
  color: var(--bk-faint);
}
</style>