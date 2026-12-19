<template>
  <div class="risk-monitor">
    <PageHeader
      title="风控中心"
      description="实时 P&L、回撤、敞口、风控告警与 TCA 交易成本分析监控。"
    >
      <template #actions>
        <el-button :icon="Refresh" circle size="small" @click="loadData" :loading="loading" aria-label="刷新" />
      </template>
    </PageHeader>

    <el-alert
      v-if="loadError"
      class="risk-load-error"
      type="error"
      :closable="false"
      show-icon
      :title="`风控数据加载失败：${loadError}`"
    >
      <el-button link type="primary" @click="loadData">重试</el-button>
    </el-alert>

    <PageCard>
    <el-tabs v-model="activeTab" @tab-change="handleTabChange">
      <!-- 实时 P&L -->
      <el-tab-pane label="实时 P&L" name="pnl">
        <DataTable :data="pnlData" :loading="loading" :density="pnlPrefs.density.value" stripe>
          <template #toolbar>
            <TablePrefsControl
              :columns="PNL_COLUMNS"
              :hidden="[...pnlPrefs.hidden.value]"
              :density="pnlPrefs.density.value"
              @toggle="pnlPrefs.toggleHidden"
              @update:density="pnlPrefs.setDensity"
              @reset="pnlPrefs.reset"
            />
          </template>
          <el-table-column prop="instanceId" label="实例 ID" width="160" />
          <el-table-column v-if="!pnlPrefs.isHidden('status')" prop="status" label="状态" width="100" />
          <el-table-column v-if="!pnlPrefs.isHidden('businessDate')" prop="businessDate" label="业务日期" width="120" />
          <el-table-column v-if="!pnlPrefs.isHidden('dailyPnl')" prop="dailyPnl" label="当日盈亏" width="120" align="right">
            <template #default="{ row }">
              <PnlText :value="row.dailyPnl" mode="amount" />
            </template>
          </el-table-column>
          <el-table-column v-if="!pnlPrefs.isHidden('totalPnl')" prop="totalPnl" label="累计盈亏" width="120" align="right">
            <template #default="{ row }">
              <PnlText :value="row.totalPnl" mode="amount" />
            </template>
          </el-table-column>
          <el-table-column v-if="!pnlPrefs.isHidden('equity')" prop="equity" label="净值" width="120" align="right">
            <template #default="{ row }"><NumberCell :value="row.equity" /></template>
          </el-table-column>
          <el-table-column v-if="!pnlPrefs.isHidden('initialCapital')" prop="initialCapital" label="初始资金" width="120" align="right">
            <template #default="{ row }"><NumberCell :value="row.initialCapital" /></template>
          </el-table-column>
        </DataTable>
      </el-tab-pane>

      <!-- 回撤监控 -->
      <el-tab-pane label="回撤监控" name="drawdown">
        <DataTable :data="drawdownData" :loading="loading" :density="drawdownPrefs.density.value" stripe>
          <template #toolbar>
            <TablePrefsControl
              :columns="DRAWDOWN_COLUMNS"
              :hidden="[...drawdownPrefs.hidden.value]"
              :density="drawdownPrefs.density.value"
              @toggle="drawdownPrefs.toggleHidden"
              @update:density="drawdownPrefs.setDensity"
              @reset="drawdownPrefs.reset"
            />
          </template>
          <el-table-column prop="instanceId" label="实例 ID" width="160" />
          <el-table-column v-if="!drawdownPrefs.isHidden('status')" prop="status" label="状态" width="100" />
          <el-table-column v-if="!drawdownPrefs.isHidden('maxDrawdown')" prop="maxDrawdown" label="最大回撤" width="140" align="right">
            <template #default="{ row }">
              <NumberCell :value="row.maxDrawdown" :formatter="toPercent" />
            </template>
          </el-table-column>
          <el-table-column v-if="!drawdownPrefs.isHidden('currentDrawdown')" prop="currentDrawdown" label="当前回撤" width="140" align="right">
            <template #default="{ row }">
              <NumberCell :value="row.currentDrawdown" :formatter="toPercent" />
            </template>
          </el-table-column>
        </DataTable>
      </el-tab-pane>

      <!-- 敞口监控 -->
      <el-tab-pane label="敞口监控" name="exposure">
        <el-alert v-if="exposureData?.greeks" :title="`Greeks: ${exposureData.greeks}`" type="info" :closable="false" style="margin-bottom: 12px" />
        <DataTable :data="exposureData?.positions || []" :loading="loading" :density="exposurePrefs.density.value" stripe>
          <template #toolbar>
            <TablePrefsControl
              :columns="EXPOSURE_COLUMNS"
              :hidden="[...exposurePrefs.hidden.value]"
              :density="exposurePrefs.density.value"
              @toggle="exposurePrefs.toggleHidden"
              @update:density="exposurePrefs.setDensity"
              @reset="exposurePrefs.reset"
            />
          </template>
          <el-table-column prop="instanceId" label="实例 ID" width="160" />
          <el-table-column v-if="!exposurePrefs.isHidden('symbol')" prop="symbol" label="标的" width="120" />
          <el-table-column v-if="!exposurePrefs.isHidden('quantity')" prop="quantity" label="持仓量" width="120" align="right">
            <template #default="{ row }"><NumberCell :value="row.quantity" /></template>
          </el-table-column>
          <el-table-column v-if="!exposurePrefs.isHidden('marketValue')" prop="marketValue" label="市值" width="140" align="right">
            <template #default="{ row }"><NumberCell :value="row.marketValue" /></template>
          </el-table-column>
        </DataTable>
      </el-tab-pane>

      <!-- 风控告警 -->
      <el-tab-pane label="风控告警" name="alerts">
        <DataTable :data="alertsData" :loading="loading" :density="alertPrefs.density.value" stripe>
          <template #toolbar>
            <TablePrefsControl
              :columns="ALERT_COLUMNS"
              :hidden="[...alertPrefs.hidden.value]"
              :density="alertPrefs.density.value"
              @toggle="alertPrefs.toggleHidden"
              @update:density="alertPrefs.setDensity"
              @reset="alertPrefs.reset"
            />
          </template>
          <el-table-column prop="ruleName" label="规则名称" width="180" />
          <el-table-column v-if="!alertPrefs.isHidden('ruleType')" prop="ruleType" label="规则类型" width="120" />
          <el-table-column v-if="!alertPrefs.isHidden('triggerValue')" label="触发值" width="120" align="right">
            <template #default="{ row }">
              <span :class="{ 'text-danger': isBreached(row) }"><NumberCell :value="row.triggerValue" /></span>
            </template>
          </el-table-column>
          <el-table-column v-if="!alertPrefs.isHidden('threshold')" prop="threshold" label="阈值" width="120" align="right">
            <template #default="{ row }"><NumberCell :value="row.threshold" /></template>
          </el-table-column>
          <el-table-column v-if="!alertPrefs.isHidden('instanceId')" prop="instanceId" label="实例" width="140" />
          <el-table-column v-if="!alertPrefs.isHidden('createTime')" prop="createTime" label="时间" width="180" />
          <el-table-column v-if="!alertPrefs.isHidden('message')" prop="message" label="告警信息" min-width="200" show-overflow-tooltip />
        </DataTable>
      </el-tab-pane>

      <!-- TCA -->
      <el-tab-pane label="TCA 交易成本" name="tca">
        <template v-if="tcaData && (tcaData.orderCount ?? 0) > 0">
          <div class="tca-metrics">
            <div class="tca-metric">
              <span class="tca-metric__label">委托笔数</span>
              <span class="tca-metric__value"><NumberCell :value="tcaData.orderCount" :decimals="0" /></span>
            </div>
            <div class="tca-metric">
              <span class="tca-metric__label">总成本</span>
              <span class="tca-metric__value"><NumberCell :value="tcaData.totalCost" :decimals="2" /></span>
            </div>
            <div class="tca-metric">
              <span class="tca-metric__label">佣金</span>
              <span class="tca-metric__value"><NumberCell :value="tcaData.totalCommission" :decimals="2" /></span>
            </div>
            <div class="tca-metric">
              <span class="tca-metric__label">滑点成本</span>
              <span class="tca-metric__value"><NumberCell :value="tcaData.totalSlippageCost" :decimals="2" /></span>
            </div>
            <div class="tca-metric">
              <span class="tca-metric__label">市场冲击</span>
              <span class="tca-metric__value"><NumberCell :value="tcaData.totalMarketImpact" :decimals="2" /></span>
            </div>
            <div class="tca-metric">
              <span class="tca-metric__label">机会成本</span>
              <span class="tca-metric__value"><NumberCell :value="tcaData.totalOpportunityCost" :decimals="2" /></span>
            </div>
            <div class="tca-metric">
              <span class="tca-metric__label">实施落差</span>
              <span class="tca-metric__value"><NumberCell :value="tcaData.totalImplementationShortfall" :decimals="2" /></span>
            </div>
            <div class="tca-metric">
              <span class="tca-metric__label">平均单笔成本</span>
              <span class="tca-metric__value"><NumberCell :value="tcaData.avgCostPerOrder" :decimals="2" /></span>
            </div>
          </div>
          <p v-if="tcaData.note" class="tca-note">{{ tcaData.note }}</p>
          <DataTable :data="tcaData.analyses || []" :loading="loading" :density="tcaPrefs.density.value" stripe>
            <template #toolbar>
              <TablePrefsControl
                :columns="TCA_COLUMNS"
                :hidden="[...tcaPrefs.hidden.value]"
                :density="tcaPrefs.density.value"
                @toggle="tcaPrefs.toggleHidden"
                @update:density="tcaPrefs.setDensity"
                @reset="tcaPrefs.reset"
              />
            </template>
            <el-table-column prop="symbol" label="标的" width="110" />
            <el-table-column v-if="!tcaPrefs.isHidden('action')" prop="action" label="方向" width="80" />
            <el-table-column v-if="!tcaPrefs.isHidden('clientOrderId')" prop="clientOrderId" label="委托号" min-width="160" show-overflow-tooltip />
            <el-table-column v-if="!tcaPrefs.isHidden('orderQty')" prop="orderQty" label="委托量" width="100" align="right" />
            <el-table-column v-if="!tcaPrefs.isHidden('filledQty')" prop="filledQty" label="成交量" width="100" align="right" />
            <el-table-column v-if="!tcaPrefs.isHidden('avgFillPrice')" prop="avgFillPrice" label="成交均价" width="110" align="right">
              <template #default="{ row }"><NumberCell :value="row.avgFillPrice" :decimals="3" /></template>
            </el-table-column>
            <el-table-column v-if="!tcaPrefs.isHidden('commission')" prop="commission" label="佣金" width="100" align="right">
              <template #default="{ row }"><NumberCell :value="row.commission" :decimals="2" /></template>
            </el-table-column>
            <el-table-column v-if="!tcaPrefs.isHidden('slippageCost')" prop="slippageCost" label="滑点成本" width="110" align="right">
              <template #default="{ row }"><NumberCell :value="row.slippageCost" :decimals="2" /></template>
            </el-table-column>
            <el-table-column v-if="!tcaPrefs.isHidden('marketImpact')" prop="marketImpact" label="市场冲击" width="110" align="right">
              <template #default="{ row }"><NumberCell :value="row.marketImpact" :decimals="2" /></template>
            </el-table-column>
            <el-table-column v-if="!tcaPrefs.isHidden('opportunityCost')" prop="opportunityCost" label="机会成本" width="110" align="right">
              <template #default="{ row }"><NumberCell :value="row.opportunityCost" :decimals="2" /></template>
            </el-table-column>
            <el-table-column v-if="!tcaPrefs.isHidden('implementationShortfall')" prop="implementationShortfall" label="实施落差" width="110" align="right">
              <template #default="{ row }"><NumberCell :value="row.implementationShortfall" :decimals="2" /></template>
            </el-table-column>
            <el-table-column v-if="!tcaPrefs.isHidden('totalCost')" prop="totalCost" label="总成本" width="110" align="right">
              <template #default="{ row }"><NumberCell :value="row.totalCost" :decimals="2" /></template>
            </el-table-column>
            <el-table-column v-if="!tcaPrefs.isHidden('totalCostBps')" prop="totalCostBps" label="成本(bp)" width="100" align="right">
              <template #default="{ row }"><NumberCell :value="row.totalCostBps" :decimals="2" /></template>
            </el-table-column>
          </DataTable>
        </template>
        <el-empty v-else-if="!loading" description="暂无已成交委托，TCA 交易成本分析暂无可计算数据" />
      </el-tab-pane>
    </el-tabs>
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { getRiskPnl, getRiskExposure, getRiskDrawdown, getRiskAlerts, getRiskTca } from '@/api/modules/quant-risk'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PnlText from '@/components/business/PnlText.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'

const PNL_COLUMNS = [
  { key: 'status', label: '状态' },
  { key: 'businessDate', label: '业务日期' },
  { key: 'dailyPnl', label: '当日盈亏' },
  { key: 'totalPnl', label: '累计盈亏' },
  { key: 'equity', label: '净值' },
  { key: 'initialCapital', label: '初始资金' },
]
const DRAWDOWN_COLUMNS = [
  { key: 'status', label: '状态' },
  { key: 'maxDrawdown', label: '最大回撤' },
  { key: 'currentDrawdown', label: '当前回撤' },
]
const EXPOSURE_COLUMNS = [
  { key: 'symbol', label: '标的' },
  { key: 'quantity', label: '持仓量' },
  { key: 'marketValue', label: '市值' },
]
const ALERT_COLUMNS = [
  { key: 'ruleType', label: '规则类型' },
  { key: 'triggerValue', label: '触发值' },
  { key: 'threshold', label: '阈值' },
  { key: 'instanceId', label: '实例' },
  { key: 'createTime', label: '时间' },
  { key: 'message', label: '告警信息' },
]
const TCA_COLUMNS = [
  { key: 'action', label: '方向' },
  { key: 'clientOrderId', label: '委托号' },
  { key: 'orderQty', label: '委托量' },
  { key: 'filledQty', label: '成交量' },
  { key: 'avgFillPrice', label: '成交均价' },
  { key: 'commission', label: '佣金' },
  { key: 'slippageCost', label: '滑点成本' },
  { key: 'marketImpact', label: '市场冲击' },
  { key: 'opportunityCost', label: '机会成本' },
  { key: 'implementationShortfall', label: '实施落差' },
  { key: 'totalCost', label: '总成本' },
  { key: 'totalCostBps', label: '成本(bp)' },
]
const pnlPrefs = useTablePrefs('quant.risk.pnl')
const drawdownPrefs = useTablePrefs('quant.risk.drawdown')
const exposurePrefs = useTablePrefs('quant.risk.exposure')
const alertPrefs = useTablePrefs('quant.risk.alerts')
const tcaPrefs = useTablePrefs('quant.risk.tca')

interface RiskPnlRow {
  instanceId?: string
  status?: string
  businessDate?: string
  dailyPnl?: number | string | null
  totalPnl?: number | string | null
  equity?: number | string | null
  initialCapital?: number | string | null
}
interface RiskDrawdownRow {
  instanceId?: string
  status?: string
  maxDrawdown?: number | string | null
  currentDrawdown?: number | string | null
}
interface RiskExposurePosition {
  instanceId?: string
  symbol?: string
  quantity?: number | string | null
  marketValue?: number | string | null
}
interface RiskExposureView {
  greeks?: string
  positions?: RiskExposurePosition[]
}
interface RiskAlertRow {
  ruleName?: string
  ruleType?: string
  triggerValue?: number | string | null
  threshold?: number | string | null
  instanceId?: string
  createTime?: string
  message?: string
}
interface RiskTcaAnalysis {
  symbol?: string
  action?: string
  clientOrderId?: string
  orderQty?: number | string | null
  filledQty?: number | string | null
  avgFillPrice?: number | string | null
  commission?: number | string | null
  slippageCost?: number | string | null
  marketImpact?: number | string | null
  opportunityCost?: number | string | null
  implementationShortfall?: number | string | null
  totalCost?: number | string | null
  totalCostBps?: number | string | null
}
interface RiskTcaView {
  orderCount?: number
  totalCost?: number | string | null
  totalCommission?: number | string | null
  totalSlippageCost?: number | string | null
  totalMarketImpact?: number | string | null
  totalOpportunityCost?: number | string | null
  totalImplementationShortfall?: number | string | null
  avgCostPerOrder?: number | string | null
  analyses?: RiskTcaAnalysis[]
  note?: string
}

/** 回撤比率 → 百分比文本；非有限值回退占位，不补 0 */
function toPercent(v: number | string): string {
  const n = Number(v)
  return Number.isFinite(n) ? `${(n * 100).toFixed(2)}%` : '-'
}

/** 触发值越过阈值即判触线，用于高亮告警单元格；缺阈值/触发值不判越线 */
function isBreached(row: RiskAlertRow): boolean {
  const t = Number(row.triggerValue)
  const h = Number(row.threshold)
  return Number.isFinite(t) && Number.isFinite(h) && t > h
}

const activeTab = ref('pnl')
const loading = ref(false)
const loadError = ref('')
const pnlData = ref<RiskPnlRow[]>([])
const drawdownData = ref<RiskDrawdownRow[]>([])
const exposureData = ref<RiskExposureView | null>(null)
const alertsData = ref<RiskAlertRow[]>([])
const tcaData = ref<RiskTcaView | null>(null)

async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    if (activeTab.value === 'pnl') pnlData.value = ((await getRiskPnl()).data as RiskPnlRow[]) || []
    else if (activeTab.value === 'drawdown') drawdownData.value = ((await getRiskDrawdown()).data as RiskDrawdownRow[]) || []
    else if (activeTab.value === 'exposure') exposureData.value = ((await getRiskExposure()).data as RiskExposureView)
    else if (activeTab.value === 'alerts') alertsData.value = ((await getRiskAlerts({ limit: 50 })).data as RiskAlertRow[]) || []
    else if (activeTab.value === 'tca') tcaData.value = ((await getRiskTca({})).data as RiskTcaView)
  } catch (e) {
    // 接口失败不能留一张空表冒充“没有风险”；给出原因和重试入口
    loadError.value = e instanceof Error ? e.message || '未知错误' : '未知错误'
  } finally {
    loading.value = false
  }
}

function handleTabChange() { loadData() }
onMounted(() => loadData())
</script>

<style scoped>
.risk-monitor { padding: 16px }
.risk-load-error { margin-bottom: 12px }
.text-danger { color: var(--el-color-danger) }
.tca-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.tca-metric {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  background: var(--el-fill-color-light);
  border-radius: var(--kk-radius-sm);
}
.tca-metric__label { font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
.tca-metric__value { font-size: var(--kk-font-size-title); }
.tca-note { margin: 0 0 12px; font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
</style>
