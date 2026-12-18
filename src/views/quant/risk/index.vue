<template>
  <div class="risk-monitor">
    <PageHeader
      title="风控中心"
      description="实时 P&L、回撤、敞口与风控告警监控；TCA 交易成本分析待 Phase 3 上线。"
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
        <DataTable :data="pnlData" :loading="loading" stripe>
          <el-table-column prop="instanceId" label="实例 ID" width="160" />
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column prop="businessDate" label="业务日期" width="120" />
          <el-table-column prop="dailyPnl" label="当日盈亏" width="120" align="right">
            <template #default="{ row }">
              <PnlText :value="row.dailyPnl" mode="amount" />
            </template>
          </el-table-column>
          <el-table-column prop="totalPnl" label="累计盈亏" width="120" align="right">
            <template #default="{ row }">
              <PnlText :value="row.totalPnl" mode="amount" />
            </template>
          </el-table-column>
          <el-table-column prop="equity" label="净值" width="120" align="right">
            <template #default="{ row }"><NumberCell :value="row.equity" /></template>
          </el-table-column>
          <el-table-column prop="initialCapital" label="初始资金" width="120" align="right">
            <template #default="{ row }"><NumberCell :value="row.initialCapital" /></template>
          </el-table-column>
        </DataTable>
      </el-tab-pane>

      <!-- 回撤监控 -->
      <el-tab-pane label="回撤监控" name="drawdown">
        <DataTable :data="drawdownData" :loading="loading" stripe>
          <el-table-column prop="instanceId" label="实例 ID" width="160" />
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column prop="maxDrawdown" label="最大回撤" width="140" align="right">
            <template #default="{ row }">
              <NumberCell :value="row.maxDrawdown" :formatter="toPercent" />
            </template>
          </el-table-column>
          <el-table-column prop="currentDrawdown" label="当前回撤" width="140" align="right">
            <template #default="{ row }">
              <NumberCell :value="row.currentDrawdown" :formatter="toPercent" />
            </template>
          </el-table-column>
        </DataTable>
      </el-tab-pane>

      <!-- 敞口监控 -->
      <el-tab-pane label="敞口监控" name="exposure">
        <el-alert v-if="exposureData?.greeks" :title="`Greeks: ${exposureData.greeks}`" type="info" :closable="false" style="margin-bottom: 12px" />
        <DataTable :data="exposureData?.positions || []" :loading="loading" stripe>
          <el-table-column prop="instanceId" label="实例 ID" width="160" />
          <el-table-column prop="symbol" label="标的" width="120" />
          <el-table-column prop="quantity" label="持仓量" width="120" align="right">
            <template #default="{ row }"><NumberCell :value="row.quantity" /></template>
          </el-table-column>
          <el-table-column prop="marketValue" label="市值" width="140" align="right">
            <template #default="{ row }"><NumberCell :value="row.marketValue" /></template>
          </el-table-column>
        </DataTable>
      </el-tab-pane>

      <!-- 风控告警 -->
      <el-tab-pane label="风控告警" name="alerts">
        <DataTable :data="alertsData" :loading="loading" stripe>
          <el-table-column prop="ruleName" label="规则名称" width="180" />
          <el-table-column prop="ruleType" label="规则类型" width="120" />
          <el-table-column label="触发值" width="120" align="right">
            <template #default="{ row }">
              <span :class="{ 'text-danger': isBreached(row) }"><NumberCell :value="row.triggerValue" /></span>
            </template>
          </el-table-column>
          <el-table-column prop="threshold" label="阈值" width="120" align="right">
            <template #default="{ row }"><NumberCell :value="row.threshold" /></template>
          </el-table-column>
          <el-table-column prop="instanceId" label="实例" width="140" />
          <el-table-column prop="createTime" label="时间" width="180" />
          <el-table-column prop="message" label="告警信息" min-width="200" show-overflow-tooltip />
        </DataTable>
      </el-tab-pane>

      <!-- TCA -->
      <el-tab-pane label="TCA 交易成本" name="tca">
        <el-result icon="info" title="TCA 交易成本分析" sub-title="Phase 3 实现：佣金/滑点/市场冲击/时间成本">
          <template #extra>
            <el-tag v-for="f in tcaData?.plannedFeatures || []" :key="f" style="margin: 4px">{{ f }}</el-tag>
          </template>
        </el-result>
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
interface RiskTcaView {
  plannedFeatures?: string[]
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
</style>
