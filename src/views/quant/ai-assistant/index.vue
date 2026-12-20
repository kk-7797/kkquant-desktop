<script setup lang="ts">
/**
 * AI 量化助手（S8a · AI 量化辅助 MVP 演示路径）
 *
 * 登录态下把「AI 生成策略 → 本机回测 → 模拟盘摘要」串成一条可演示路径：
 *  - ① AI 生成策略：复用云侧 chatAssistant（/ai/generate/strategy/dialog，scene=assistant）
 *  - ② 本机回测：复用 local.runLocalBacktest，直连 127.0.0.1:18788 本机引擎（零出网）
 *  - ③ 模拟盘摘要：复用 local.getLocalPaperSummary
 *
 * 纪律（参见 S7-S8 执行记录）：运行态若本机引擎/行情源不可用，按错误原样展示，
 * 绝不把失败伪装成「跑通」。
 */
import { computed, onMounted, ref } from 'vue'
import { chatAssistant, type DialogGenResp } from '@/api/modules/ai'
import {
  runLocalBacktest,
  getLocalPaperSummary,
  listLocalBacktestStrategies,
  type LocalBacktestResult
} from '@/api/modules/local'
import { unwrapApi } from '@/utils/api-response'
import { formatMetric, hasMissingMetric } from '@/utils/metric-display'
import ResultFields from '@/components/business/ResultFields.vue'

const idea = ref('')
const stockCode = ref('')
// 回测策略是引擎内置枚举（POST /api/backtest 只认 STRATEGIES 里的名字），必须是下拉，不能手填
const backtestStrategy = ref('sma_cross')
const backtestStrategies = ref<string[]>([])
const strategyError = ref('')

/** 与 BacktestView 的 BUILTIN_LABELS 保持一致，下拉里显示中文名 */
const STRATEGY_LABELS: Record<string, string> = {
  sma_cross: '双均线交叉',
  buy_and_hold: '买入持有',
  rsi_reversal: 'RSI 反转',
  kdj_reversal: 'KDJ 反转（J 值）',
  boll_breakout: '布林突破',
  macd_cross: 'MACD 交叉',
}

function strategyLabel(key: string): string {
  return STRATEGY_LABELS[key] ? `${STRATEGY_LABELS[key]} · ${key}` : key
}

async function loadStrategies() {
  strategyError.value = ''
  try {
    const r = await listLocalBacktestStrategies()
    backtestStrategies.value = r.strategies ?? []
  } catch (e) {
    // 引擎没起时不要假装有列表：保留手头这一项，并把失败原因显式告知用户
    backtestStrategies.value = []
    strategyError.value = '内置策略列表读取失败：' + (e instanceof Error ? e.message : String(e))
  }
  if (backtestStrategies.value.length && !backtestStrategies.value.includes(backtestStrategy.value)) {
    backtestStrategy.value = backtestStrategies.value[0]
  }
}

onMounted(loadStrategies)

const genResult = ref<DialogGenResp | null>(null)
const genError = ref('')
const genLoading = ref(false)

const btResult = ref<LocalBacktestResult | null>(null)
const btError = ref('')
const btLoading = ref(false)

const paper = ref<Record<string, unknown> | null>(null)
const paperError = ref('')
const paperLoading = ref(false)

/** 指标空值统一显示"—"：后端回 null 表示"没算出来"，显示 0 会被当成真实成绩 */
const fmtMetric = formatMetric

/** 三个扩展指标里有任一项缺值就提示口径，避免用户把 — 读成 0 */
const metricsUnavailable = computed(() => hasMissingMetric(btResult.value))

async function genStrategy() {
  if (genLoading.value) return
  const text = idea.value.trim()
  if (!text) {
    genError.value = '请输入策略想法（自然语言描述）'
    return
  }
  genLoading.value = true
  genError.value = ''
  genResult.value = null
  try {
    const res = await chatAssistant({ message: text })
    genResult.value = unwrapApi<DialogGenResp>(res)
  } catch (e) {
    genError.value = e instanceof Error ? e.message : String(e)
  } finally {
    genLoading.value = false
  }
}

async function runBacktest() {
  if (btLoading.value) return
  const code = stockCode.value.trim()
  const strategy = backtestStrategy.value.trim()
  if (!code || !strategy) {
    btError.value = '请填写股票代码与回测策略名'
    return
  }
  btLoading.value = true
  btError.value = ''
  btResult.value = null
  try {
    btResult.value = await runLocalBacktest({ code, strategy })
  } catch (e) {
    btError.value = e instanceof Error ? e.message : String(e)
  } finally {
    btLoading.value = false
  }
}

async function loadPaper() {
  if (paperLoading.value) return
  paperLoading.value = true
  paperError.value = ''
  try {
    paper.value = await getLocalPaperSummary()
  } catch (e) {
    paperError.value = e instanceof Error ? e.message : String(e)
  } finally {
    paperLoading.value = false
  }
}
</script>

<template>
  <div class="aa">
    <header class="aa-head">
      <h1>AI 量化助手</h1>
      <p class="aa-sub">登录态演示路径：AI 生成策略 → 本机回测 → 模拟盘摘要</p>
    </header>

    <!-- ① AI 生成策略 -->
    <section class="aa-card">
      <h3>① AI 生成策略（云侧）</h3>
      <p class="aa-tip">自然语言描述你的策略想法，由云端 AI 生成可落地的策略代码并做自检。</p>
      <textarea v-model="idea" class="aa-input" rows="3"
        placeholder="例如：均线金叉策略，标的 600519，止损 5%，仓位 20%" />
      <button class="aa-btn" :disabled="genLoading" @click="genStrategy">
        {{ genLoading ? '生成中…' : '生成策略' }}
      </button>
      <div v-if="genError" class="aa-err">{{ genError }}</div>
      <div v-if="genResult" class="aa-gen">
        <div v-if="genResult.suggestedName" class="aa-name">策略名：{{ genResult.suggestedName }}</div>
        <div v-if="genResult.message" class="aa-msg">{{ genResult.message }}</div>
        <div v-if="genResult.strategyCode" class="aa-code">
          <pre>{{ genResult.strategyCode }}</pre>
        </div>
        <div v-if="genResult.selfCheck && Object.keys(genResult.selfCheck).length" class="aa-check">
          <div v-for="(v, k) in genResult.selfCheck" :key="k" class="aa-check-row">
            <span :class="['aa-dot', v.pass ? 'ok' : 'fail']">{{ v.pass ? '✓' : '✗' }}</span>
            <b>{{ k }}</b>
            <span v-if="v.message" class="aa-check-msg">{{ v.message }}</span>
          </div>
        </div>
        <div v-if="genResult.warnings?.length" class="aa-warn">
          <div v-for="w in genResult.warnings" :key="w">⚠️ {{ w }}</div>
        </div>
        <div v-if="genResult.mcpUnavailable" class="aa-warn">⚠️ MCP 工具暂不可用，已降级处理。</div>
      </div>
    </section>

    <!-- ② 本机回测 -->
    <section class="aa-card">
      <h3>② 本机回测（直连 127.0.0.1:18788，零出网）</h3>
      <p class="aa-tip">使用本机量化引擎对指定策略做回测；行情源未就绪时后端会返回 503/501，按原样报错。</p>
      <div class="aa-row">
        <label>股票代码<input v-model="stockCode" class="aa-field" placeholder="600519" /></label>
        <label>回测策略
          <select v-model="backtestStrategy" class="aa-field aa-select" aria-label="回测策略">
            <option v-if="!backtestStrategies.includes(backtestStrategy)" :value="backtestStrategy">{{ strategyLabel(backtestStrategy) }}</option>
            <option v-for="s in backtestStrategies" :key="s" :value="s">{{ strategyLabel(s) }}</option>
          </select>
        </label>
        <button class="aa-btn" :disabled="btLoading" @click="runBacktest">
          {{ btLoading ? '回测中…' : '运行回测' }}
        </button>
      </div>
      <div v-if="strategyError" class="aa-err">
        {{ strategyError }}
        <button class="aa-btn aa-retry" @click="loadStrategies">重试</button>
      </div>
      <div v-if="btError" class="aa-err">{{ btError }}</div>
      <div v-if="btResult" class="aa-metrics">
        <div><span>收益</span><b :class="btResult.return_pct >= 0 ? 'up' : 'down'">{{ btResult.return_pct }}%</b></div>
        <div><span>最大回撤</span><b>{{ btResult.max_drawdown_pct }}%</b></div>
        <div><span>成交笔数</span><b>{{ btResult.trades?.total ?? 0 }}</b></div>
        <div><span>胜率</span><b>{{ btResult.trades?.win_rate ?? 0 }}%</b></div>
        <div><span>年化</span><b :class="(btResult.annualized_return ?? 0) > 0 ? 'up' : (btResult.annualized_return ?? 0) < 0 ? 'down' : ''">{{ fmtMetric(btResult.annualized_return, '%') }}</b></div>
        <div><span>夏普</span><b>{{ fmtMetric(btResult.sharpe_ratio) }}</b></div>
        <div><span>卡玛</span><b>{{ fmtMetric(btResult.calmar_ratio) }}</b></div>
        <div v-if="metricsUnavailable" class="aa-note">— 表示本次回测没算出该指标（净值曲线不足或没有波动/回撤），不是 0</div>
      </div>
    </section>

    <!-- ③ 模拟盘摘要 -->
    <section class="aa-card">
      <h3>③ 模拟盘摘要（本机）</h3>
      <button class="aa-btn" :disabled="paperLoading" @click="loadPaper">
        {{ paperLoading ? '读取中…' : '刷新模拟盘摘要' }}
      </button>
      <div v-if="paperError" class="aa-err">{{ paperError }}</div>
      <ResultFields v-if="!paperError" :data="paper" empty-text="暂无模拟盘摘要" />
    </section>
  </div>
</template>

<style scoped>
.aa { min-height: 100%; padding: 24px; background: var(--kk-bg-content); color: var(--kk-text-primary); max-width: 880px; margin: 0 auto; }
.aa-head { margin-bottom: 20px; }
.aa-head h1 { font-size: var(--kk-font-size-2xl); margin: 0 0 6px; color: var(--kk-text-primary); }
.aa-sub { color: var(--kk-text-tertiary); font-size: var(--kk-font-size-body); margin: 0; }
.aa-card { background: var(--kk-bg-card); border: 1px solid var(--kk-border); border-radius: var(--kk-radius-md); padding: 18px; margin-bottom: 16px; }
.aa-card h3 { margin: 0 0 6px; font-size: var(--kk-font-size-lg); color: var(--kk-text-primary); }
.aa-tip { color: var(--kk-text-tertiary); font-size: var(--kk-font-size-sm); line-height: 1.6; margin: 0 0 12px; }
.aa-input { width: 100%; box-sizing: border-box; background: var(--kk-bg-content); color: var(--kk-text-primary); border: 1px solid var(--kk-border); border-radius: var(--kk-radius-sm); padding: 10px; font-family: inherit; resize: vertical; }
.aa-row { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; }
.aa-row label { display: flex; flex-direction: column; gap: 4px; font-size: var(--kk-font-size-sm); color: var(--kk-text-secondary); }
.aa-field { background: var(--kk-bg-content); color: var(--kk-text-primary); border: 1px solid var(--kk-border); border-radius: var(--kk-radius-sm); padding: 7px 9px; font-size: var(--kk-font-size-body); }
.aa-select { min-width: 210px; cursor: pointer; }
.aa-select option { color: var(--kk-text-primary); background: var(--kk-bg-card); }
.aa-btn { padding: 9px 16px; border: none; border-radius: var(--kk-radius-sm); background: var(--kk-brand); color: var(--kk-text-primary); font-size: var(--kk-font-size-base); cursor: pointer; align-self: flex-start; }
.aa-btn:disabled { opacity: .55; cursor: not-allowed; }
.aa-err { color: var(--kk-danger); font-size: var(--kk-font-size-body); margin-top: 10px; }
.aa-retry { margin-left: 8px; padding: 3px 10px; font-size: var(--kk-font-size-sm); }
.aa-gen { margin-top: 12px; border-top: 1px solid var(--kk-border); padding-top: 12px; }
.aa-name { color: var(--kk-text-primary); font-size: var(--kk-font-size-body); margin-bottom: 6px; }
.aa-msg { color: var(--kk-text-tertiary); font-size: var(--kk-font-size-body); margin-bottom: 8px; }
.aa-code pre { background: var(--kk-bg-content); border: 1px solid var(--kk-border); border-radius: var(--kk-radius-sm); padding: 10px; font-size: var(--kk-font-size-sm); color: var(--kk-text-tertiary); max-height: 240px; overflow: auto; white-space: pre-wrap; }
.aa-check { margin-top: 8px; font-size: var(--kk-font-size-body); }
.aa-check-row { display: flex; align-items: center; gap: 6px; margin: 2px 0; color: var(--kk-text-primary); }
.aa-dot.ok { color: var(--kk-success); }
.aa-dot.fail { color: var(--kk-danger); }
.aa-check-msg { color: var(--kk-text-secondary); font-size: var(--kk-font-size-sm); }
.aa-warn { color: var(--kk-warn); font-size: var(--kk-font-size-sm); margin-top: 6px; }
.aa-metrics { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px 14px; margin-top: 12px; font-size: var(--kk-font-size-body); color: var(--kk-text-tertiary); }
.aa-metrics b { color: var(--kk-text-primary); margin-left: 4px; }
.aa-metrics b.up { color: var(--kk-finance-up); }
.aa-metrics b.down { color: var(--kk-finance-down); }
</style>
