<script setup lang="ts">
/**
 * 首次启动向导（Phase1-C）。
 *
 * 4 步：环境自检 → 一键修复 → 渠道就绪(kkdate/kktrade) → 首次回测入口。
 * 复用已有能力（useFirstRunWizard → getLocalHealth / repairLocalRuntime / startMarketApp ...），
 * 每步未就绪都显示「具体原因 + 可执行修法」，绝不静默跳过或假装成功（失败必须显性）。
 *
 * 出现时机：首次启动（App 挂载时 isWizardFinished() 为 false）或设置页主动重开；
 * 「跳过向导」与「完成」都会写本机记录，之后启动不再自动弹出。
 * 非首次但用户想再看：设置页按钮 → requestWizardOpen() → openTick 自增 → 这里重开。
 */
import { ref, watch, computed } from 'vue'
import { useRouter } from 'vue-router'
import {
  useFirstRunWizard,
  WIZARD_STEPS,
  isWizardFinished,
  requestWizardOpen,
  useWizardOpenTick,
  type StepStatus
} from '@/composables/useFirstRunWizard'
import { isTauri } from '@/composables/useTauri'

const router = useRouter()
const w = useFirstRunWizard()
const openTick = useWizardOpenTick()

/** 浏览器预览：本机 Python / 引擎探测都不可用，但仍给出明确说明，不假装成功 */
const preview = !isTauri()
const visible = ref(false)
/** 设置页重开与首次自动弹出共用：打开时重置状态并重跑第①步 */
let opened = false

function openWizard() {
  if (opened) return
  opened = true
  w.reset()
  visible.value = true
  void w.runEnvCheck()
}

function closeWizard() {
  visible.value = false
  opened = false
}

/** 跳过：记住选择后关闭，后续启动不再弹 */
function onSkip() {
  w.skip()
  closeWizard()
}

/** 完成：记住选择并关闭，是否跳转回测由按钮单独触发 */
function onFinish() {
  w.finish()
  closeWizard()
}

/** 第④步：记住已完成并直接打开本机回测页（standalone 走 /agent/backtest） */
function goBacktest() {
  w.finish()
  closeWizard()
  router.push('/agent/backtest').catch(() => {})
}

/** 进入下一步：先推进，再触发该步的自动检测（渠道步） */
async function onNext() {
  if (!w.canAdvance.value) return
  w.next()
  await w.enterStep(w.stepIndex.value)
}

/** 一键修复成功且已推进后无需额外动作；这里仅处理「本步无需修复」的确认推进 */
async function acknowledgeAndNext() {
  w.acknowledge(w.stepIndex.value, '已确认：本机运行环境无需修复')
  await onNext()
}

// App 挂载时若未读过记录，首次自动弹出；openTick 变化表示用户主动重开（即使已完成）
if (!isWizardFinished()) {
  // 下一个 tick 打开，避免与 App 首屏启动层抢渲染
  Promise.resolve().then(openWizard)
}
watch(openTick, () => {
  w.reset()
  opened = false
  openWizard()
})

const STEP_STATUS_LABEL: Record<StepStatus, string> = {
  pending: '未检测',
  ok: '就绪',
  warn: '待处理',
  fail: '失败'
}
const stepStatus = computed(() => w.current.value?.status ?? 'pending')
</script>

<template>
  <el-dialog
    v-model="visible"
    title="首次启动向导"
    width="720px"
    class="first-run-wizard"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="true"
  >
    <p class="fw-lead">
      只需 4 步，把本机运行环境与交易通道准备好。每一步都会告诉你当前状态和怎么修；
      现在没准备好也没关系，可以随时跳过，稍后在「设置」里重新打开。
    </p>

    <el-alert
      v-if="preview"
      type="warning"
      :closable="false"
      show-icon
      title="当前是浏览器预览：本机 Python / 引擎 / 交易网关的检测与修复只在桌面客户端可用，下面仅作只读说明。"
    />

    <el-steps :active="w.stepIndex.value" align-center finish-status="success" class="fw-steps">
      <el-step
        v-for="(s, i) in WIZARD_STEPS"
        :key="s.key"
        :title="s.title"
        :description="s.hint"
        :status="i === w.stepIndex.value ? 'process' : i < w.stepIndex.value ? 'finish' : 'wait'"
      />
    </el-steps>

    <div class="fw-body">
      <!-- ① 环境自检 -->
      <section v-if="w.stepIndex.value === 0" class="fw-panel">
        <h3 class="fw-panel-title">第 1 步 · 环境自检</h3>
        <p v-if="w.loading.value" class="fw-muted">正在检测本机 Python、依赖与引擎…</p>
        <template v-else>
          <ul v-if="w.steps.value[0].details.length" class="fw-details">
            <li v-for="d in w.steps.value[0].details" :key="d.label" class="fw-detail">
              <span class="fw-detail-label">{{ d.label }}</span>
              <span class="fw-detail-value" :class="`tone-${d.tone}`">{{ d.value }}</span>
            </li>
          </ul>
          <p class="fw-state" :class="`tone-${stepStatus}`">
            <span class="fw-state-tag">{{ STEP_STATUS_LABEL[stepStatus] }}</span>
            {{ w.steps.value[0].reason || '尚未完成自检。' }}
          </p>
          <p v-if="w.steps.value[0].fix" class="fw-fix">修法：{{ w.steps.value[0].fix }}</p>
          <pre v-if="w.diag.value" class="fw-diag">{{ w.diag.value }}</pre>
          <el-button size="small" :loading="w.loading.value" @click="w.runEnvCheck()">重新自检</el-button>
        </template>
      </section>

      <!-- ② 一键修复 -->
      <section v-else-if="w.stepIndex.value === 1" class="fw-panel">
        <h3 class="fw-panel-title">第 2 步 · 一键修复</h3>
        <p class="fw-muted">
          运行环境异常时可自动重建：停引擎 → 清理损坏环境 → 离线重装 → 重新拉起。
          只动本机运行环境，不联网、不上传数据，期间请勿关闭客户端。
        </p>
        <p v-if="w.loading.value && w.progress.value" class="fw-progress">{{ w.progress.value }}</p>
        <template v-else>
          <p class="fw-state" :class="`tone-${stepStatus}`">
            <span class="fw-state-tag">{{ STEP_STATUS_LABEL[stepStatus] }}</span>
            {{ w.steps.value[1].reason || '尚未执行修复。若环境已就绪，可直接确认跳过本步。' }}
          </p>
          <p v-if="w.steps.value[1].fix" class="fw-fix">修法：{{ w.steps.value[1].fix }}</p>
          <ul v-if="w.steps.value[1].details.length" class="fw-details">
            <li v-for="d in w.steps.value[1].details" :key="d.label" class="fw-detail">
              <span class="fw-detail-label">{{ d.label }}</span>
              <span class="fw-detail-value" :class="`tone-${d.tone}`">{{ d.value }}</span>
            </li>
          </ul>
        </template>
        <div class="fw-actions">
          <el-button size="small" type="primary" :loading="w.loading.value" @click="w.runRepair()">执行一键修复</el-button>
        </div>
      </section>

      <!-- ③ 渠道就绪 -->
      <section v-else-if="w.stepIndex.value === 2" class="fw-panel">
        <h3 class="fw-panel-title">第 3 步 · 渠道就绪（kkdate / kktrade）</h3>
        <p v-if="w.loading.value" class="fw-muted">正在读取 kkdate 行情与 kktrade 交易网关状态…</p>
        <template v-else>
          <ul v-if="w.steps.value[2].details.length" class="fw-details">
            <li v-for="d in w.steps.value[2].details" :key="d.label" class="fw-detail">
              <span class="fw-detail-label">{{ d.label }}</span>
              <span class="fw-detail-value" :class="`tone-${d.tone}`">{{ d.value }}</span>
            </li>
          </ul>
          <p class="fw-state" :class="`tone-${stepStatus}`">
            <span class="fw-state-tag">{{ STEP_STATUS_LABEL[stepStatus] }}</span>
            {{ w.steps.value[2].reason || '尚未完成渠道检测。' }}
          </p>
          <p v-if="w.steps.value[2].fix" class="fw-fix">修法：{{ w.steps.value[2].fix }}</p>
          <p v-if="w.launchText.value" class="fw-muted">{{ w.launchText.value }}</p>
          <div class="fw-actions">
            <el-button size="small" :loading="w.loading.value" @click="w.runChannelCheck()">重新检测</el-button>
            <el-button size="small" :loading="w.loading.value" @click="w.launchKkdate()">一键启动 kkdate</el-button>
          </div>
        </template>
      </section>

      <!-- ④ 首次回测入口 -->
      <section v-else class="fw-panel">
        <h3 class="fw-panel-title">第 4 步 · 首次回测入口</h3>
        <p class="fw-muted">
          环境就绪后，从回测页挑一个内置策略跑一次，就能看到净值、回撤与成交明细。
          读不到行情时界面会明确报错，不会给你一个假的 0 收益。
        </p>
        <ul class="fw-details">
          <li class="fw-detail"><span class="fw-detail-label">去向</span><span class="fw-detail-value">回测任务（本机）</span></li>
          <li class="fw-detail"><span class="fw-detail-label">路由</span><span class="fw-detail-value">/agent/backtest</span></li>
        </ul>
        <div class="fw-actions">
          <el-button size="small" type="primary" @click="goBacktest">完成并打开回测</el-button>
        </div>
      </section>
    </div>

    <template #footer>
      <div class="fw-footer">
        <button type="button" class="fw-skip" @click="onSkip">跳过向导</button>
        <div class="fw-footer-right">
          <el-button v-if="w.stepIndex.value > 0 && w.stepIndex.value < 3" @click="w.prev()">上一步</el-button>
          <!-- 修复步：允许环境本来就好的用户确认跳过后推进 -->
          <el-button v-if="w.stepIndex.value === 1" type="primary" :loading="w.loading.value" @click="acknowledgeAndNext">
            本步无需修复，继续
          </el-button>
          <el-button
            v-if="w.stepIndex.value < 3"
            type="primary"
            :disabled="!w.canAdvance.value"
            @click="onNext"
          >
            下一步
          </el-button>
          <el-button v-else @click="onFinish">完成（留在当前页）</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped lang="scss">
.first-run-wizard {
  --el-dialog-bg-color: var(--kk-bg-card);
}

.fw-lead {
  margin: 0 0 14px;
  font-size: var(--kk-font-size-body);
  line-height: 1.7;
  color: var(--kk-text-secondary);
}

.fw-steps { margin-bottom: 20px; }

.fw-body { min-height: 180px; }

.fw-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.fw-panel-title {
  margin: 0;
  font-size: var(--kk-font-size-md);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.fw-muted {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-tertiary);
}

.fw-details {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 10px 12px;
  list-style: none;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-bg-content);
}

.fw-detail {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  font-size: var(--kk-font-size-sm);
}

.fw-detail-label { color: var(--kk-text-muted); flex: none; }
.fw-detail-value { text-align: right; color: var(--kk-text-secondary); word-break: break-all; }

.fw-state {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin: 0;
  font-size: var(--kk-font-size-body);
  line-height: 1.6;
}

.fw-state-tag {
  flex: none;
  font-size: var(--kk-font-size-xs);
  padding: 1px 8px;
  border-radius: var(--kk-radius-chip);
  border: 1px solid currentColor;
}

.fw-fix {
  margin: 0;
  padding: 8px 12px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.7;
  color: var(--kk-text-secondary);
  background: var(--kk-bg-card-hover);
  border-left: 3px solid var(--kk-color-warning);
  border-radius: var(--kk-radius-xs);
}

.fw-progress {
  margin: 0;
  padding: 8px 12px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-color-success);
  background: var(--kk-success-bg);
  border-radius: var(--kk-radius-control);
}

.fw-diag {
  margin: 0;
  max-height: 140px;
  overflow: auto;
  padding: 8px 10px;
  font-size: var(--kk-font-size-xs);
  line-height: 1.6;
  color: var(--kk-text-tertiary);
  background: var(--kk-bg-sunken);
  border-radius: var(--kk-radius-xs);
  white-space: pre-wrap;
}

.fw-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.tone-ok { color: var(--kk-color-success); }
.tone-warn { color: var(--kk-color-warning); }
.tone-fail,
.tone-error { color: var(--kk-color-danger); }

.fw-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.fw-footer-right { display: flex; gap: 10px; }

.fw-skip {
  border: none;
  background: none;
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
  padding: 6px 4px;
}
.fw-skip:hover { color: var(--kk-text-primary); }
</style>
