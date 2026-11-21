<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import { api, errText, type BacktestResult } from '../api'

const market = ref('USHA')
const code = ref('600000')
const strategy = ref('sma_cross')
const count = ref(500)
const cash = ref(1_000_000)
const commission = ref(0.0003)
const strategies = ref<string[]>([])

// 策略参数
const fast = ref(5)
const slow = ref(20)
const period = ref(14)
const oversold = ref(30)
const overbought = ref(70)

const result = ref<BacktestResult | null>(null)
const running = ref(false)
const chartEl = ref<HTMLDivElement | null>(null)
const chart = shallowRef<echarts.ECharts | null>(null)

api.strategies().then((r) => (strategies.value = r.strategies)).catch(() => {})

const hasParams = computed(() => strategy.value !== 'buy_and_hold')

function buildParams(): Record<string, number> {
  if (strategy.value === 'sma_cross') return { fast: fast.value, slow: slow.value }
  if (strategy.value === 'rsi_reversal')
    return { period: period.value, oversold: oversold.value, overbought: overbought.value }
  return {}
}

function renderEquity(res: BacktestResult) {
  if (!chartEl.value) return
  if (!chart.value) chart.value = echarts.init(chartEl.value)
  const curve = res.equity_curve ?? []
  chart.value.setOption({
    animation: false,
    tooltip: { trigger: 'axis' },
    grid: { left: 70, right: 24, top: 24, bottom: 40 },
    xAxis: { type: 'category', data: curve.map((p) => p.date) },
    yAxis: { type: 'value', scale: true, splitLine: { show: true } },
    dataZoom: [{ type: 'inside' }, { type: 'slider' }],
    series: [{
      type: 'line', data: curve.map((p) => p.value), smooth: true,
      showSymbol: false, lineStyle: { width: 2, color: '#6366f1' },
      areaStyle: { color: 'rgba(99,102,241,0.12)' },
      markLine: {
        silent: true, symbol: 'none',
        data: [{ yAxis: res.initial_cash, lineStyle: { color: '#9ca3af', type: 'dashed' } }],
      },
    }],
  }, true)
}

async function run() {
  running.value = true
  try {
    result.value = await api.backtest({
      market: market.value, code: code.value, strategy: strategy.value,
      count: count.value, cash: cash.value, interval: 'day', adjust: 'forward',
      commission: commission.value, params: buildParams(),
    })
    renderEquity(result.value)
  } catch (e) {
    const msg = errText(e)
    ElMessage.error(msg)
    // 浏览器版没有「一键修复」按钮可点，给一条能照做的说明：桌面客户端点设置里的修复
    if (msg.includes('回测组件') || msg.includes('可选依赖') || /backtrader/i.test(msg)) {
      ElMessage.info('本机引擎缺少回测组件：在客户端「设置 → 本机引擎」点「一键修复」即可自动补齐')
    }
  } finally {
    running.value = false
  }
}

// --- 组合回测 ---
const mode = ref<'single' | 'portfolio'>('single')
const portfolioSymbols = ref([
  { market: 'USHA', code: '600000', weight: 50 },
  { market: 'USHA', code: '000001', weight: 50 },
])
const portfolioResult = ref<any>(null)

function addSymbol() {
  portfolioSymbols.value.push({ market: 'USHA', code: '', weight: 10 })
}
function removeSymbol(i: number) {
  portfolioSymbols.value.splice(i, 1)
}

async function runPortfolio() {
  running.value = true
  try {
    portfolioResult.value = await api.portfolioBacktest({
      symbols: portfolioSymbols.value.filter(s => s.code),
      strategy: strategy.value, count: count.value, cash: cash.value,
      interval: 'day', adjust: 'forward',
      commission: commission.value, params: buildParams(),
    })
    renderPortfolioEquity()
  } catch (e) {
    ElMessage.error(errText(e))
  } finally {
    running.value = false
  }
}

function renderPortfolioEquity() {
  if (!chartEl.value || !portfolioResult.value) return
  if (!chart.value) chart.value = echarts.init(chartEl.value)
  const curve = portfolioResult.value.equity_curve ?? []
  chart.value.setOption({
    animation: false,
    tooltip: { trigger: 'axis' },
    grid: { left: 70, right: 24, top: 24, bottom: 40 },
    xAxis: { type: 'category', data: curve.map((p: any) => p.date) },
    yAxis: { type: 'value', scale: true },
    dataZoom: [{ type: 'inside' }, { type: 'slider' }],
    series: [{
      type: 'line', data: curve.map((p: any) => p.value), smooth: true,
      showSymbol: false, lineStyle: { width: 2, color: '#6366f1' },
      areaStyle: { color: 'rgba(99,102,241,0.12)' },
    }],
  }, true)
}

onBeforeUnmount(() => chart.value?.dispose())
</script>

<template>
  <div class="qd-page">
    <div class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">回测（backtrader · 事件驱动，与实盘语义一致）</h3>
        <el-radio-group v-model="mode">
          <el-radio-button value="single">单标的</el-radio-button>
          <el-radio-button value="portfolio">组合回测</el-radio-button>
        </el-radio-group>
      </div>

      <div v-if="mode === 'single'" class="qd-row" style="margin-top:10px">
        <el-select v-model="market" style="width:120px">
          <el-option label="沪A USHA" value="USHA" />
          <el-option label="深A USZA" value="USZA" />
        </el-select>
        <el-input v-model="code" placeholder="6 位代码" style="width:150px" />
        <el-select v-model="strategy" style="width:170px">
          <el-option v-for="s in strategies" :key="s" :label="s" :value="s" />
        </el-select>
        <el-input-number v-model="count" :min="60" :max="3000" :step="100" style="width:150px" />
        <el-input-number v-model="cash" :min="10000" :step="100000" style="width:170px" />
        <el-input-number v-model="commission" :min="0" :max="0.01" :step="0.0001"
                         :precision="4" style="width:150px" />
        <span class="qd-muted">手续费率</span>
        <el-button type="primary" :loading="running" @click="run">运行回测</el-button>
      </div>

      <div v-if="mode === 'portfolio'" style="margin-top:10px">
        <div class="qd-row">
          <el-select v-model="strategy" style="width:170px">
            <el-option v-for="s in strategies" :key="s" :label="s" :value="s" />
          </el-select>
          <el-input-number v-model="count" :min="60" :max="3000" :step="100" style="width:150px" />
          <el-input-number v-model="cash" :min="10000" :step="100000" style="width:170px" />
          <el-input-number v-model="commission" :min="0" :max="0.01" :step="0.0001"
                           :precision="4" style="width:150px" />
          <el-button size="small" @click="addSymbol">加标的</el-button>
          <el-button type="primary" :loading="running" @click="runPortfolio">运行组合回测</el-button>
        </div>
        <el-table :data="portfolioSymbols" size="small" style="margin-top:8px">
          <el-table-column label="市场" width="120">
            <template #default="{ row }">
              <el-select v-model="row.market" size="small" style="width:100px">
                <el-option label="沪A" value="USHA" />
                <el-option label="深A" value="USZA" />
              </el-select>
            </template>
          </el-table-column>
          <el-table-column label="代码">
            <template #default="{ row }">
              <el-input v-model="row.code" size="small" placeholder="6 位代码" />
            </template>
          </el-table-column>
          <el-table-column label="权重(%)" width="120">
            <template #default="{ row }">
              <el-input-number v-model="row.weight" :min="1" :max="100" size="small" />
            </template>
          </el-table-column>
          <el-table-column label="操作" width="80">
            <template #default="{ $index }">
              <el-button size="small" type="danger" @click="removeSymbol($index)">删</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div v-if="hasParams" class="qd-row" style="margin-top:10px">
        <span class="qd-muted">策略参数：</span>
        <template v-if="strategy === 'sma_cross'">
          <el-input-number v-model="fast" :min="2" :max="60" style="width:120px" />
          <span class="qd-muted">快线</span>
          <el-input-number v-model="slow" :min="5" :max="250" style="width:120px" />
          <span class="qd-muted">慢线</span>
        </template>
        <template v-if="strategy === 'rsi_reversal'">
          <el-input-number v-model="period" :min="2" :max="50" style="width:120px" />
          <span class="qd-muted">周期</span>
          <el-input-number v-model="oversold" :min="5" :max="50" style="width:120px" />
          <span class="qd-muted">超卖</span>
          <el-input-number v-model="overbought" :min="50" :max="95" style="width:120px" />
          <span class="qd-muted">超买</span>
        </template>
      </div>

      <div class="qd-muted" style="margin-top:8px">
        K 线数据实时取自 FQGate（不可用时走 guling 通道兜底）；回测引擎不落盘，结果仅用于本次展示。
      </div>
    </div>

    <div v-if="result && mode === 'single'" class="qd-grid">
      <div class="qd-stat">
        <div class="label">期末权益</div>
        <div class="value">{{ result.final_value.toLocaleString() }}</div>
      </div>
      <div class="qd-stat">
        <div class="label">收益</div>
        <div class="value" :style="{ color: result.pnl >= 0 ? '#ef4444' : '#10b981' }">
          {{ result.pnl.toLocaleString() }}
        </div>
        <div class="qd-muted">{{ result.return_pct }}%</div>
      </div>
      <div class="qd-stat">
        <div class="label">最大回撤</div>
        <div class="value">{{ result.max_drawdown_pct }}%</div>
      </div>
      <div class="qd-stat">
        <div class="label">胜率</div>
        <div class="value">{{ result.trades.win_rate }}%</div>
        <div class="qd-muted">
          {{ result.trades.total }} 笔（赢 {{ result.trades.won }} / 亏 {{ result.trades.lost }}）
        </div>
      </div>
    </div>

    <div v-if="result && mode === 'single'" class="qd-card">
      <h3>净值曲线（{{ result.bars }} 根 K 线）</h3>
      <div ref="chartEl" style="height:360px" />
    </div>

    <div v-if="result?.fills?.length && mode === 'single'" class="qd-card">
      <h3>成交明细（最近 {{ result.fills.length }} 笔）</h3>
      <el-table :data="result.fills" size="small" height="280">
        <el-table-column prop="status" label="状态" width="90" />
        <el-table-column label="方向" width="80">
          <template #default="{ row }">{{ row.is_buy ? '买入' : '卖出' }}</template>
        </el-table-column>
        <el-table-column prop="size" label="数量" width="100" />
        <el-table-column prop="price" label="成交价" width="110" />
        <el-table-column prop="value" label="金额" width="130" />
        <el-table-column prop="commission" label="手续费" />
      </el-table>
    </div>

    <div v-if="portfolioResult && mode === 'portfolio'" class="qd-grid">
      <div class="qd-stat">
        <div class="label">组合期末权益</div>
        <div class="value">{{ portfolioResult.final_value.toLocaleString() }}</div>
      </div>
      <div class="qd-stat">
        <div class="label">组合收益</div>
        <div class="value" :style="{ color: portfolioResult.pnl >= 0 ? '#ef4444' : '#10b981' }">
          {{ portfolioResult.pnl.toLocaleString() }}
        </div>
        <div class="qd-muted">{{ portfolioResult.return_pct }}%</div>
      </div>
    </div>

    <div v-if="portfolioResult && mode === 'portfolio'" class="qd-card">
      <h3>组合净值曲线</h3>
      <div ref="chartEl" style="height:360px" />
    </div>

    <div v-if="portfolioResult?.per_symbol && mode === 'portfolio'" class="qd-card">
      <h3>各标的表现</h3>
      <el-table :data="Object.entries(portfolioResult.per_symbol).map(([k, v]) => ({ symbol: k, ...v }))"
                size="small">
        <el-table-column prop="symbol" label="标的" />
        <el-table-column prop="final_value" label="期末权益" />
        <el-table-column prop="return_pct" label="收益%" />
        <el-table-column prop="max_drawdown_pct" label="最大回撤%" />
        <el-table-column prop="trades" label="交易笔数" />
      </el-table>
    </div>

    <div v-if="portfolioResult?.correlation && mode === 'portfolio'" class="qd-card">
      <h3>相关性矩阵</h3>
      <pre class="qd-mono" style="background:#f9fafb;padding:10px;border-radius:6px">{{
        JSON.stringify(portfolioResult.correlation, null, 2)
      }}</pre>
    </div>
  </div>
</template>
