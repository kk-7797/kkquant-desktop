<!--
  只读 Web 演示页（/demo，Layout 之外的全屏降噪页）。

  产品硬约束：这是纯展示 Demo。
  - 只展示样例回测结果与样例风控状态，不连接本机引擎、行情源、账本或交易通道；
  - 不 import 任何下单 / 策略发布 / 策略启动 API，页面上也没有任何写入口；
  - 所有数值都是写死的样例，顶部与每个区块都显式标注「演示数据 · 非真实行情 · 不可下单」。
-->
<script setup lang="ts">
import { ref } from 'vue'
import {
  DEMO_DISCLAIMER,
  dualThresholds,
  equitySeries,
  performanceMetrics,
  riskGates,
  riskRules,
  tradeRecords
} from './mockData'

/** 两个区块用原生按钮切换，不引任何 UI 依赖，也不产生任何业务动作 */
type TabKey = 'backtest' | 'risk'
const activeTab = ref<TabKey>('backtest')

// ── 确定性净值曲线几何（纯计算，不依赖 ECharts / 真实数据）─────────────
const CHART_W = 720
const CHART_H = 260
const PAD = { left: 44, right: 12, top: 14, bottom: 36 }
const plotW = CHART_W - PAD.left - PAD.right
const plotH = CHART_H - PAD.top - PAD.bottom

const values = equitySeries.flatMap((p) => [p.equity, p.benchmark])
const low = Math.min(...values) - (Math.max(...values) - Math.min(...values)) * 0.12
const high = Math.max(...values) + (Math.max(...values) - Math.min(...values)) * 0.12

function xAt(i: number): number {
  return PAD.left + (i / (equitySeries.length - 1)) * plotW
}

function yAt(v: number): number {
  return PAD.top + ((high - v) / (high - low)) * plotH
}

const equityPolyline = equitySeries
  .map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.equity).toFixed(1)}`)
  .join(' ')
const benchmarkPolyline = equitySeries
  .map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.benchmark).toFixed(1)}`)
  .join(' ')
const equityArea = `${PAD.left},${PAD.top + plotH} ${equityPolyline} ${PAD.left + plotW},${PAD.top + plotH}`

const gridLines = [0, 1, 2, 3, 4].map((i) => {
  const value = low + ((high - low) * i) / 4
  return { key: i, value: value.toFixed(3), y: yAt(value).toFixed(1) }
})

const axisLabels = [0, 7, 15, equitySeries.length - 1].map((i) => ({
  key: i,
  date: equitySeries[i].date.slice(5),
  x: xAt(i)
}))

function money(v: number): string {
  return v.toFixed(2)
}

function signed(v: number): string {
  return `${v >= 0 ? '+' : ''}${money(v)}`
}
</script>

<template>
  <div class="rd-scope">
    <div class="rd-frame">
      <!-- 顶部：全屏降噪顶栏，右侧状态只有「只读」，没有任何操作按钮 -->
      <header class="rd-topbar">
        <div class="brand"><span class="brand-mark">KK</span><b>Quant</b></div>
        <span class="topbar-title">只读演示</span>
        <div class="spacer" />
        <span class="read-only-pill">只读浏览 · 无写入口</span>
      </header>

      <main class="rd-body">
        <div class="page-head">
          <h1>回测与风控 · 只读演示</h1>
          <p>用样例数据展示页面形态：回测结果怎么读、风控闸门怎么看。本页不连接本机引擎，也不发起任何交易。</p>
        </div>

        <!-- 全局免责声明：只读演示的核心标识，任何区块都不能绕开它 -->
        <div class="disclaimer" role="note">
          <span class="disclaimer-badge">演示数据</span>
          <span>{{ DEMO_DISCLAIMER }}</span>
          <span class="disclaimer-extra">数值为确定性样例，刷新不变；不可用于决策，不可下单</span>
        </div>

        <div class="tabs" role="tablist" aria-label="演示区块">
          <button
            type="button"
            role="tab"
            :aria-selected="activeTab === 'backtest'"
            class="tab"
            :class="{ active: activeTab === 'backtest' }"
            @click="activeTab = 'backtest'"
          >
            回测结果展示
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="activeTab === 'risk'"
            class="tab"
            :class="{ active: activeTab === 'risk' }"
            @click="activeTab = 'risk'"
          >
            风控面板展示
          </button>
        </div>

        <!-- (a) 回测结果展示 -->
        <section v-if="activeTab === 'backtest'" class="panel" role="tabpanel" aria-label="回测结果展示">
          <div class="panel-head">
            <h2>样例回测结果</h2>
            <span class="sample-tag">样例数据 · 只读</span>
          </div>

          <div class="metric-grid">
            <div v-for="m in performanceMetrics" :key="m.label" class="metric-card">
              <span class="metric-label">{{ m.label }}</span>
              <strong class="metric-value">{{ m.value }}</strong>
              <span class="metric-hint">{{ m.hint }}</span>
            </div>
          </div>

          <div class="chart-card">
            <div class="card-title">
              <span>样例净值曲线</span>
              <span class="legend"><i class="legend-equity" />策略（样例）</span>
              <span class="legend"><i class="legend-benchmark" />基准（样例）</span>
            </div>
            <svg class="equity-chart" :viewBox="`0 0 ${CHART_W} ${CHART_H}`" role="img" aria-label="样例净值曲线，非真实行情">
              <defs>
                <linearGradient id="rd-equity-fill" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" style="stop-color: var(--kk-chart-1); stop-opacity: 0.3" />
                  <stop offset="100%" style="stop-color: var(--kk-chart-1); stop-opacity: 0" />
                </linearGradient>
              </defs>
              <g class="chart-grid">
                <line v-for="g in gridLines" :key="g.key" :x1="PAD.left" :y1="g.y" :x2="CHART_W - PAD.right" :y2="g.y" />
                <text v-for="g in gridLines" :key="`t-${g.key}`" :x="PAD.left - 6" :y="Number(g.y) + 4" text-anchor="end">
                  {{ g.value }}
                </text>
              </g>
              <polygon :points="equityArea" fill="url(#rd-equity-fill)" class="equity-area" />
              <polyline :points="benchmarkPolyline" class="benchmark-line" />
              <polyline :points="equityPolyline" class="equity-line" />
              <text v-for="a in axisLabels" :key="a.key" :x="a.x" y="248" text-anchor="middle">{{ a.date }}</text>
            </svg>
            <p class="chart-note">横轴为样例周度采样点，纵轴为归一化净值（起点 1.000）。曲线仅演示展示方式，不对应任何真实行情。</p>
          </div>

          <div class="table-card">
            <div class="card-title">
              <span>样例成交明细</span>
              <span class="muted">历史回测记录，仅展示，不可执行</span>
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>日期</th>
                    <th>标的</th>
                    <th>方向</th>
                    <th class="num">样例价格</th>
                    <th class="num">样例数量</th>
                    <th class="num">样例盈亏</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="(t, i) in tradeRecords" :key="i">
                    <td>{{ t.date }}</td>
                    <td>{{ t.name }} <span class="symbol">{{ t.symbol }}</span></td>
                    <td>
                      <span class="action-tag" :class="t.action === '开仓' ? 'open' : 'close'">{{ t.action }}</span>
                    </td>
                    <td class="num">{{ money(t.price) }}</td>
                    <td class="num">{{ t.quantity }}</td>
                    <td class="num" :class="t.pnl > 0 ? 'pnl-up' : t.pnl < 0 ? 'pnl-down' : ''">
                      {{ t.pnl === 0 ? '—' : signed(t.pnl) }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <!-- (b) 风控面板展示 -->
        <section v-else class="panel" role="tabpanel" aria-label="风控面板展示">
          <div class="panel-head">
            <h2>样例风控面板</h2>
            <span class="sample-tag">样例数据 · 只读</span>
          </div>

          <div class="gate-grid">
            <div v-for="g in riskGates" :key="g.name" class="gate-card">
              <div class="gate-top">
                <span class="gate-name">{{ g.name }}</span>
                <span class="gate-state" :class="g.state === '正常' ? 'ok' : g.state === '关注' ? 'warn' : 'off'">
                  {{ g.state }}
                </span>
              </div>
              <p>{{ g.detail }}</p>
            </div>
          </div>

          <div class="section-title">
            <h3>双门槛判定（样例）</h3>
            <span class="muted">只展示判定口径，不申请也不开启任何权限</span>
          </div>
          <div class="threshold-grid">
            <div v-for="t in dualThresholds" :key="t.name" class="threshold-card">
              <div class="threshold-head">
                <strong>{{ t.name }}</strong>
                <span class="sample-tag">样例</span>
              </div>
              <p class="threshold-summary">{{ t.summary }}</p>
              <ul>
                <li v-for="line in t.lines" :key="line">{{ line }}</li>
              </ul>
              <p class="threshold-note">{{ t.note }}</p>
            </div>
          </div>

          <div class="table-card">
            <div class="card-title">
              <span>样例风控规则</span>
              <span class="muted">全部为只读展示，异常状态不触发任何真实处置</span>
            </div>
            <div class="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>规则</th>
                    <th>样例阈值</th>
                    <th>样例观察值</th>
                    <th>样例命中</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="r in riskRules" :key="r.name">
                    <td>{{ r.name }}</td>
                    <td>{{ r.threshold }}</td>
                    <td>{{ r.sampleResult }}</td>
                    <td>
                      <span class="hit-tag" :class="r.triggered ? 'hit' : 'safe'">
                        {{ r.triggered ? '命中（样例）' : '未命中（样例）' }}
                      </span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </section>

        <footer class="rd-footer">
          本页仅展示样例回测与样例风控状态：不连接本机引擎与真实行情，不读取账户，不发起任何交易或策略发布。
        </footer>
      </main>
    </div>
  </div>
</template>

<style scoped>
.rd-scope {
  box-sizing: border-box;
  min-height: 100vh;
  padding: var(--kk-spacing-lg);
  color: var(--kk-text-primary);
  background: var(--kk-bg-content);
  font-family: var(--kk-font-family-base);
  font-size: var(--kk-font-size-body);
}

.rd-frame {
  max-width: 1180px;
  margin: 0 auto;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-lg);
  background: var(--kk-bg-card);
  box-shadow: var(--kk-shadow-window);
  overflow: hidden;
}

.rd-topbar {
  display: flex;
  align-items: center;
  gap: var(--kk-spacing-md);
  height: 56px;
  padding: 0 var(--kk-spacing-lg);
  border-bottom: 1px solid var(--kk-border-divider);
  background: var(--kk-bg-titlebar);
}

.brand {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--kk-font-size-xl);
}

.brand-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: var(--kk-radius-sm);
  background: var(--kk-brand);
  color: var(--kk-text-on-primary);
  font-size: var(--kk-font-size-xs);
  font-weight: var(--kk-font-weight-semibold);
}

.topbar-title {
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-sm);
}

.spacer {
  flex: 1;
}

.read-only-pill,
.sample-tag {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-pill);
  background: var(--kk-bg-badge);
  color: var(--kk-text-accent);
  font-size: var(--kk-font-size-xs);
  white-space: nowrap;
}

.rd-body {
  padding: var(--kk-spacing-lg);
}

.page-head h1 {
  margin: 0 0 6px;
  font-size: var(--kk-font-size-2xl);
  font-weight: var(--kk-font-weight-semibold);
}

.page-head p {
  margin: 0;
  color: var(--kk-text-secondary);
  line-height: 1.6;
}

.disclaimer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--kk-spacing-sm);
  margin-top: var(--kk-spacing-lg);
  padding: 12px 14px;
  border: 1px solid var(--kk-warning-bg);
  border-radius: var(--kk-radius-md);
  background: var(--kk-warning-bg);
  color: var(--kk-text-primary);
  font-weight: var(--kk-font-weight-medium);
}

.disclaimer-badge {
  padding: 2px 8px;
  border-radius: var(--kk-radius-tag);
  background: var(--kk-brand);
  color: var(--kk-text-on-primary);
  font-size: var(--kk-font-size-xs);
}

.disclaimer-extra {
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-sm);
  font-weight: 400;
}

.tabs {
  display: flex;
  gap: var(--kk-spacing-sm);
  margin: var(--kk-spacing-lg) 0 var(--kk-spacing-md);
  border-bottom: 1px solid var(--kk-border-divider);
}

.tab {
  padding: 8px 16px;
  border: 1px solid transparent;
  border-bottom: none;
  border-radius: var(--kk-radius-sm) var(--kk-radius-sm) 0 0;
  background: transparent;
  color: var(--kk-text-tertiary);
  font: inherit;
  font-size: var(--kk-font-size-base);
  cursor: pointer;
}

.tab:hover {
  color: var(--kk-text-primary);
  background: var(--kk-bg-hover);
}

.tab.active {
  border-color: var(--kk-border-card);
  background: var(--kk-bg-card);
  color: var(--kk-text-accent);
  font-weight: var(--kk-font-weight-semibold);
}

.panel-head,
.card-title,
.threshold-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--kk-spacing-sm);
}

.panel-head h2 {
  margin: 0;
  font-size: var(--kk-font-size-xl);
}

.muted {
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-sm);
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: var(--kk-spacing-md);
  margin: var(--kk-spacing-md) 0;
}

.metric-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: var(--kk-spacing-md);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card-hover);
}

.metric-label {
  color: var(--kk-text-tertiary);
  font-size: var(--kk-font-size-sm);
}

.metric-value {
  font-family: var(--kk-font-family-numeric);
  font-size: var(--kk-font-size-2xl);
  color: var(--kk-text-primary);
}

.metric-hint {
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
}

.chart-card,
.table-card {
  margin-top: var(--kk-spacing-md);
  padding: var(--kk-spacing-md);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
}

.card-title {
  margin-bottom: var(--kk-spacing-sm);
  font-size: var(--kk-font-size-md);
  font-weight: var(--kk-font-weight-semibold);
}

.legend {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
  font-weight: 400;
}

.legend i {
  display: inline-block;
  width: 16px;
  height: 2px;
}

.legend-equity {
  background: var(--kk-chart-1);
}

.legend-benchmark {
  border-top: 2px dashed var(--kk-chart-2);
}

.equity-chart {
  display: block;
  width: 100%;
  height: auto;
}

.chart-grid line {
  stroke: var(--kk-border-divider);
  stroke-width: 1;
}

.chart-grid text,
.equity-chart > text {
  fill: var(--kk-text-muted);
  font-family: var(--kk-font-family-numeric);
  font-size: var(--kk-font-size-2xs);
}

.equity-line {
  fill: none;
  stroke: var(--kk-chart-1);
  stroke-width: 2.4;
  stroke-linejoin: round;
}

.benchmark-line {
  fill: none;
  stroke: var(--kk-chart-2);
  stroke-width: 1.6;
  stroke-dasharray: 6 5;
  opacity: 0.85;
}

.chart-note {
  margin: 4px 0 0;
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
}

.table-wrap {
  overflow-x: auto;
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--kk-font-size-sm);
}

th,
td {
  padding: 9px 10px;
  border-bottom: 1px solid var(--kk-border-divider);
  text-align: left;
  white-space: nowrap;
}

th {
  color: var(--kk-text-tertiary);
  background: var(--kk-bg-card-hover);
  font-weight: var(--kk-font-weight-medium);
}

tbody tr:last-child td {
  border-bottom: none;
}

.num {
  text-align: right;
  font-family: var(--kk-font-family-numeric);
}

.symbol {
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
}

.action-tag,
.hit-tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: var(--kk-radius-tag);
  font-size: var(--kk-font-size-xs);
}

.action-tag.open {
  background: var(--kk-color-primary-50);
  color: var(--kk-text-accent);
}

.action-tag.close {
  background: var(--kk-bg-hover);
  color: var(--kk-text-secondary);
}

.pnl-up {
  color: var(--kk-finance-up);
}

.pnl-down {
  color: var(--kk-finance-down);
}

.gate-grid,
.threshold-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
  gap: var(--kk-spacing-md);
  margin: var(--kk-spacing-md) 0;
}

.gate-card,
.threshold-card {
  padding: var(--kk-spacing-md);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card-hover);
}

.gate-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--kk-spacing-sm);
}

.gate-name {
  font-weight: var(--kk-font-weight-semibold);
}

.gate-state {
  padding: 2px 8px;
  border-radius: var(--kk-radius-pill);
  font-size: var(--kk-font-size-xs);
}

.gate-state.ok {
  background: var(--kk-up-bg);
  color: var(--kk-color-success);
}

.gate-state.warn {
  background: var(--kk-warning-bg);
  color: var(--kk-warning);
}

.gate-state.off {
  background: var(--kk-bg-hover);
  color: var(--kk-text-muted);
}

.gate-card p {
  margin: 8px 0 0;
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
}

.section-title {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--kk-spacing-sm);
  margin-top: var(--kk-spacing-lg);
}

.section-title h3 {
  margin: 0;
  font-size: var(--kk-font-size-lg);
}

.threshold-head strong {
  font-size: var(--kk-font-size-md);
}

.threshold-summary {
  margin: 8px 0;
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-sm);
}

.threshold-card ul {
  margin: 0;
  padding-left: 18px;
  color: var(--kk-text-primary);
  font-family: var(--kk-font-family-numeric);
  font-size: var(--kk-font-size-sm);
  line-height: 1.8;
}

.threshold-note {
  margin: 10px 0 0;
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
}

.hit-tag.safe {
  background: var(--kk-up-bg);
  color: var(--kk-color-success);
}

.hit-tag.hit {
  background: var(--kk-danger-bg);
  color: var(--kk-color-danger);
}

.rd-footer {
  margin-top: var(--kk-spacing-lg);
  padding-top: var(--kk-spacing-md);
  border-top: 1px solid var(--kk-border-divider);
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
  line-height: 1.6;
}
</style>
