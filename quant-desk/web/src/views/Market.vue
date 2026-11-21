<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { api, errText, normalizeKlines } from '../api'

const market = ref('USHA')
const code = ref('600000')
const count = ref(180)
const interval = ref('day')
const adjust = ref('forward')

const quoteRows = ref<any[]>([])
const klineRows = ref<any[]>([])
// 行情数据源：fqgate=直连（可离线于中继）/ trader_fallback=guling 通道兜底
const quoteSource = ref('')
const klineSource = ref('')
const SOURCE_LABEL: Record<string, string> = {
  fqgate: 'FQGate 直连',
  trader_fallback: 'guling 兜底',
}
function sourceText(s: string) {
  return s ? (SOURCE_LABEL[s] ?? s) : '—'
}
function sourceTagType(s: string) {
  return s === 'fqgate' ? 'success' : s === 'trader_fallback' ? 'warning' : 'info'
}
const chartEl = ref<HTMLDivElement | null>(null)
const chart = shallowRef<echarts.ECharts | null>(null)

// --- AI 预测面板状态 -------------------------------------------------------
const aiResult = ref<any | null>(null)
const aiLoading = ref(false)

const probUp = computed(() => aiResult.value?.prob_up ?? 0)
const signalText = computed(() => {
  const s = aiResult.value?.signal
  return s === 'buy' ? '买入' : s === 'sell' ? '卖出' : '持有'
})
// 信号配色：买入=红（涨）、卖出=绿（跌）、持有=灰
const signalClass = computed(() => {
  const s = aiResult.value?.signal
  return s === 'buy' ? 'bull' : s === 'sell' ? 'bear' : 'flat'
})
const modelText = computed(() => {
  const m = aiResult.value?.model
  if (m === 'rule_based') return '规则基线（未训练）'
  if (m === 'onnx') return '蒸馏模型（ONNX）'
  return m ?? '—'
})

// --- 大跌风险预警（可选能力，后端无风险模型时不显示） -----------------------
const hasRisk = computed(() => aiResult.value?.risk_prob != null)
const riskProb = computed(() => Number(aiResult.value?.risk_prob ?? 0))
const riskLabel = computed(() => String(aiResult.value?.risk_label ?? '—'))
// 风险等级 1-6 → 配色：安全=绿、中性=灰、偏高=橙、高/很高=红
const riskClass = computed(() => {
  const lv = Number(aiResult.value?.risk_level ?? 0)
  if (lv >= 5) return 'danger'
  if (lv === 4) return 'warn'
  if (lv === 3) return 'mid'
  return 'safe'
})
// --- 仓位建议（风险分的业务闭环；后端未启用风险模型时为空） -----------------
const posPct = computed(() => aiResult.value?.position_pct ?? null)
const posAction = computed(() => String(aiResult.value?.position_action ?? '—'))
const posReason = computed(() => String(aiResult.value?.advice_reason ?? ''))
const posCaveat = computed(() => String(aiResult.value?.advice_caveat ?? ''))
// evidence: backtested=回测有支撑 / extrapolated=外推，无直接回测证据
const posEvidence = computed(() => String(aiResult.value?.evidence ?? ''))
const alertLevel = computed(() => String(aiResult.value?.alert_level ?? 'none'))
const alertTagType = computed(() =>
  alertLevel.value === 'P0' ? 'danger' : alertLevel.value === 'P1' ? 'warning' : 'info')

const modelTagType = computed(() =>
  aiResult.value?.model === 'rule_based' ? 'warning' : 'success',
)

function ensureChart() {
  if (!chart.value && chartEl.value) chart.value = echarts.init(chartEl.value)
  return chart.value
}

function renderKline(rows: any[]) {
  const c = ensureChart()
  if (!c) return
  const data = normalizeKlines(rows)
  c.setOption({
    animation: false,
    tooltip: { trigger: 'axis', axisPointer: { type: 'cross' } },
    grid: [
      { left: 60, right: 20, top: 20, height: '62%' },
      { left: 60, right: 20, top: '76%', height: '16%' },
    ],
    xAxis: [
      { type: 'category', data: data.map((d) => d.date), boundaryGap: true },
      { type: 'category', gridIndex: 1, data: data.map((d) => d.date), axisLabel: { show: false } },
    ],
    yAxis: [
      { scale: true, splitLine: { show: true } },
      { gridIndex: 1, scale: true, splitLine: { show: false } },
    ],
    dataZoom: [
      { type: 'inside', xAxisIndex: [0, 1], start: 60, end: 100 },
      { type: 'slider', xAxisIndex: [0, 1], top: '93%' },
    ],
    series: [
      {
        type: 'candlestick',
        // ECharts 约定顺序：open, close, low, high
        data: data.map((d) => [d.open, d.close, d.low, d.high]),
        itemStyle: { color: '#ef4444', color0: '#10b981', borderColor: '#ef4444', borderColor0: '#10b981' },
      },
      {
        type: 'bar', xAxisIndex: 1, yAxisIndex: 1,
        data: data.map((d) => d.volume),
        itemStyle: { color: '#94a3b8' },
      },
    ],
  }, true)
}

async function loadQuote() {
  try {
    const res = await api.quote([`${market.value}${code.value}`], 'cn')
    quoteSource.value = String((res as any)?._source ?? '')
    const rows = Array.isArray(res) ? res : (res?.data ?? res?.quotes ?? [])
    quoteRows.value = Array.isArray(rows) ? rows : [rows]
  } catch (e) {
    ElMessage.error(errText(e))
  }
}

async function loadKlines() {
  try {
    const res = await api.klines(market.value, code.value, count.value, interval.value, adjust.value)
    klineSource.value = String(res?.source ?? '')
    klineRows.value = res?.klines ?? []
    renderKline(klineRows.value)
    if (!klineRows.value.length) ElMessage.warning('FQGate 未返回 K 线数据')
    else loadAIPredict()   // K 线就绪后自动推理一次
  } catch (e) {
    ElMessage.error(errText(e))
  }
}

async function loadAIPredict() {
  aiLoading.value = true
  aiResult.value = null
  try {
    const res = await api.aiPredict(market.value, code.value, count.value)
    aiResult.value = res
  } catch (e) {
    ElMessage.error(errText(e))
  } finally {
    aiLoading.value = false
  }
}

function flatten(row: any) {
  return Object.entries(row ?? {}).map(([k, v]) => `${k}: ${v}`).join('   ')
}

onBeforeUnmount(() => chart.value?.dispose())
</script>

<template>
  <div class="qd-page">
    <div class="qd-card">
      <h3>行情查询（FQGate）</h3>
      <div class="qd-row">
        <el-select v-model="market" style="width:120px">
          <el-option label="沪A USHA" value="USHA" />
          <el-option label="深A USZA" value="USZA" />
        </el-select>
        <el-input v-model="code" placeholder="6 位代码" style="width:160px" />
        <el-input-number v-model="count" :min="1" :max="2000" style="width:150px" />
        <el-select v-model="interval" style="width:110px">
          <el-option label="日线 day" value="day" />
          <el-option label="1 分钟 1m" value="1m" />
          <el-option label="5 分钟 5m" value="5m" />
        </el-select>
        <el-select v-model="adjust" style="width:130px">
          <el-option label="前复权" value="forward" />
          <el-option label="后复权" value="backward" />
          <el-option label="不复权" value="" />
        </el-select>
        <el-button type="primary" @click="loadKlines">加载 K 线</el-button>
        <el-button @click="loadQuote">实时快照</el-button>
        <el-button :loading="aiLoading" @click="loadAIPredict">AI 预测</el-button>
      </div>
    </div>

    <div class="qd-card">
      <h3>
        {{ market }}{{ code }} · K 线（{{ klineRows.length }} 根）
        <el-tag v-if="klineSource" :type="sourceTagType(klineSource)" size="small" style="margin-left:8px">
          {{ sourceText(klineSource) }}
        </el-tag>
      </h3>
      <div ref="chartEl" style="height:460px" />
      <div v-if="!klineRows.length" class="qd-muted">
        点击「加载 K 线」从 FQGate 拉取数据——行情优先走本机 FQGate 主程序，不走云端；
        FQGate 不可用时回落 guling 通道兜底（需本机 guling-trader 在线）。
      </div>
    </div>

    <div class="qd-card" v-if="quoteRows.length">
      <h3>
        实时快照
        <el-tag v-if="quoteSource" :type="sourceTagType(quoteSource)" size="small" style="margin-left:8px">
          {{ sourceText(quoteSource) }}
        </el-tag>
      </h3>
      <el-table :data="quoteRows" size="small">
        <el-table-column v-for="(v, k) in (quoteRows[0] || {})" :key="String(k)"
                         :prop="String(k)" :label="String(k)" />
      </el-table>
      <div class="qd-mono qd-muted" style="margin-top:8px">{{ flatten(quoteRows[0]) }}</div>
    </div>

    <div class="qd-card" v-if="aiLoading || aiResult">
      <h3>AI 预测 · 未来 {{ aiResult?.horizon_days ?? '—' }} 个交易日涨跌方向</h3>

      <div v-if="aiLoading" class="qd-muted">正在加载模型推理…</div>

      <template v-else-if="aiResult">
        <div class="ai-head">
          <span class="ai-signal" :class="signalClass">{{ signalText }}</span>
          <span class="ai-bias" :class="probUp >= 0.5 ? 'bull' : 'bear'">
            看{{ probUp >= 0.5 ? '多' : '空' }}
          </span>
        </div>

        <div class="ai-bar">
          <div class="ai-bar-fill" :class="probUp >= 0.5 ? 'bull' : 'bear'"
               :style="{ width: (probUp * 100).toFixed(1) + '%' }" />
        </div>
        <div class="ai-bar-labels">
          <span class="bull">涨 {{ (probUp * 100).toFixed(1) }}%</span>
          <span class="bear">跌 {{ ((1 - probUp) * 100).toFixed(1) }}%</span>
        </div>

        <div class="ai-meta">
          <el-tag :type="modelTagType" size="small">{{ modelText }}</el-tag>
          <span class="qd-muted">数据源 {{ aiResult.source }} · 样本 {{ aiResult.kline_count }} 根 · {{ aiResult.generated_at }}</span>
        </div>
        <div v-if="aiResult.note" class="qd-muted ai-note">⚠ {{ aiResult.note }}</div>

        <div v-if="hasRisk" class="ai-risk">
          <div class="ai-risk-head">
            <span>大跌风险预警</span>
            <span class="ai-risk-badge" :class="riskClass">{{ riskLabel }}</span>
            <span class="qd-mono">{{ (riskProb * 100).toFixed(1) }}%</span>
          </div>
          <div class="ai-risk-bar">
            <div class="ai-risk-fill" :class="riskClass"
                 :style="{ width: (riskProb * 100).toFixed(1) + '%' }" />
          </div>
          <div class="qd-muted ai-risk-note">{{ aiResult.risk_note }}</div>

          <div v-if="posPct != null" class="ai-pos">
            <div class="ai-pos-head">
              <span>仓位建议</span>
              <span class="ai-pos-pct" :class="riskClass">{{ posPct }}%</span>
              <span class="qd-muted">· {{ posAction }}</span>
              <el-tag v-if="alertLevel !== 'none'" :type="alertTagType" size="small">
                {{ alertLevel }} 预警
              </el-tag>
              <el-tag v-if="posEvidence === 'backtested'" type="success" size="small">
                回测支撑
              </el-tag>
              <el-tag v-else-if="posEvidence === 'extrapolated'" type="info" size="small">
                外推
              </el-tag>
            </div>
            <div class="qd-muted ai-pos-reason">{{ posReason }}</div>
            <div v-if="posCaveat" class="ai-pos-caveat">⚠ {{ posCaveat }}</div>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.ai-head { display:flex; align-items:center; gap:12px; margin-bottom:12px; }
.ai-signal { font-size:20px; font-weight:700; padding:2px 14px; border-radius:6px; }
.ai-signal.bull { color:#fff; background:#ef4444; }
.ai-signal.bear { color:#fff; background:#10b981; }
.ai-signal.flat { color:#475569; background:#e2e8f0; }
.ai-bias { font-size:14px; font-weight:600; }

.ai-bar { height:22px; border-radius:11px; background:#e2e8f0; overflow:hidden; }
.ai-bar-fill { height:100%; transition:width .4s ease; }
.ai-bar-fill.bull { background:#ef4444; }
.ai-bar-fill.bear { background:#10b981; }

.ai-bar-labels { display:flex; justify-content:space-between; font-size:13px; font-weight:600; margin-top:6px; }

.bull { color:#ef4444; }
.bear { color:#10b981; }

.ai-meta { display:flex; align-items:center; gap:10px; margin-top:14px; flex-wrap:wrap; }
.ai-note { margin-top:8px; line-height:1.5; }

.ai-risk { margin-top:16px; padding-top:12px; border-top:1px dashed #cbd5e1; }
.ai-risk-head { display:flex; align-items:center; gap:10px; font-size:13px; font-weight:600; }
.ai-risk-badge { padding:1px 10px; border-radius:5px; color:#fff; font-size:12px; }
.ai-risk-badge.safe { background:#10b981; }
.ai-risk-badge.mid { background:#64748b; }
.ai-risk-badge.warn { background:#f59e0b; }
.ai-risk-badge.danger { background:#dc2626; }
.ai-risk-bar { height:8px; border-radius:4px; background:#e2e8f0; overflow:hidden; margin-top:8px; }
.ai-risk-fill { height:100%; transition:width .4s ease; }
.ai-risk-fill.safe { background:#10b981; }
.ai-risk-fill.mid { background:#64748b; }
.ai-risk-fill.warn { background:#f59e0b; }
.ai-risk-fill.danger { background:#dc2626; }
.ai-risk-note { font-size:12px; margin-top:6px; line-height:1.5; }

.ai-pos { margin-top:12px; padding-top:10px; border-top:1px dashed #cbd5e1; }
.ai-pos-head { display:flex; align-items:center; gap:8px; font-size:13px; font-weight:600; flex-wrap:wrap; }
.ai-pos-pct { font-size:18px; font-weight:700; }
.ai-pos-pct.safe { color:#10b981; }
.ai-pos-pct.mid { color:#64748b; }
.ai-pos-pct.warn { color:#f59e0b; }
.ai-pos-pct.danger { color:#dc2626; }
.ai-pos-reason { font-size:12px; margin-top:6px; line-height:1.5; }
.ai-pos-caveat { font-size:12px; margin-top:6px; line-height:1.5; color:#b45309; }
</style>
