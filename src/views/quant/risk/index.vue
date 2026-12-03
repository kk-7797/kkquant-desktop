<template>
  <div class="risk-monitor">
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

    <el-tabs v-model="activeTab" @tab-change="handleTabChange">
      <!-- 实时 P&L -->
      <el-tab-pane label="实时 P&L" name="pnl">
        <el-table :data="pnlData" v-loading="loading" stripe size="small">
          <el-table-column prop="instanceId" label="实例 ID" width="160" />
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column prop="businessDate" label="业务日期" width="120" />
          <el-table-column prop="dailyPnl" label="当日盈亏" width="120" align="right">
            <template #default="{ row }">
              <span :class="row.dailyPnl > 0 ? 'pnl-up' : row.dailyPnl < 0 ? 'pnl-down' : ''">
                {{ row.dailyPnl != null ? Number(row.dailyPnl).toFixed(2) : '-' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column prop="totalPnl" label="累计盈亏" width="120" align="right">
            <template #default="{ row }">
              <span :class="row.totalPnl > 0 ? 'pnl-up' : row.totalPnl < 0 ? 'pnl-down' : ''">
                {{ row.totalPnl != null ? Number(row.totalPnl).toFixed(2) : '-' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column prop="equity" label="净值" width="120" align="right">
            <template #default="{ row }">{{ row.equity != null ? Number(row.equity).toFixed(2) : '-' }}</template>
          </el-table-column>
          <el-table-column prop="initialCapital" label="初始资金" width="120" align="right">
            <template #default="{ row }">{{ row.initialCapital != null ? Number(row.initialCapital).toFixed(2) : '-' }}</template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <!-- 回撤监控 -->
      <el-tab-pane label="回撤监控" name="drawdown">
        <el-table :data="drawdownData" v-loading="loading" stripe size="small">
          <el-table-column prop="instanceId" label="实例 ID" width="160" />
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column prop="maxDrawdown" label="最大回撤 %" width="140" align="right">
            <template #default="{ row }">
              <span class="text-danger">{{ row.maxDrawdown != null ? (Number(row.maxDrawdown) * 100).toFixed(2) + '%' : '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="currentDrawdown" label="当前回撤 %" width="140" align="right">
            <template #default="{ row }">
              <span class="text-danger">{{ row.currentDrawdown != null ? (Number(row.currentDrawdown) * 100).toFixed(2) + '%' : '-' }}</span>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <!-- 敞口监控 -->
      <el-tab-pane label="敞口监控" name="exposure">
        <el-alert v-if="exposureData?.greeks" :title="`Greeks: ${exposureData.greeks}`" type="info" :closable="false" style="margin-bottom: 12px" />
        <el-table :data="exposureData?.positions || []" v-loading="loading" stripe size="small">
          <el-table-column prop="instanceId" label="实例 ID" width="160" />
          <el-table-column prop="symbol" label="标的" width="120" />
          <el-table-column prop="quantity" label="持仓量" width="120" align="right" />
          <el-table-column prop="marketValue" label="市值" width="140" align="right" />
        </el-table>
      </el-tab-pane>

      <!-- 风控告警 -->
      <el-tab-pane label="风控告警" name="alerts">
        <el-table :data="alertsData" v-loading="loading" stripe size="small">
          <el-table-column prop="ruleName" label="规则名称" width="180" />
          <el-table-column prop="ruleType" label="规则类型" width="120" />
          <el-table-column prop="triggerValue" label="触发值" width="120" align="right" />
          <el-table-column prop="threshold" label="阈值" width="120" align="right" />
          <el-table-column prop="instanceId" label="实例" width="140" />
          <el-table-column prop="createTime" label="时间" width="180" />
          <el-table-column prop="message" label="告警信息" min-width="200" show-overflow-tooltip />
        </el-table>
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

    <div style="margin-top: 12px; text-align: right">
      <el-button :icon="Refresh" circle size="small" @click="loadData" :loading="loading" aria-label="刷新" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { getRiskPnl, getRiskExposure, getRiskDrawdown, getRiskAlerts, getRiskTca } from '@/api/modules/quant-risk'

const activeTab = ref('pnl')
const loading = ref(false)
const loadError = ref('')
const pnlData = ref<any[]>([])
const drawdownData = ref<any[]>([])
const exposureData = ref<any>(null)
const alertsData = ref<any[]>([])
const tcaData = ref<any>(null)

async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    if (activeTab.value === 'pnl') pnlData.value = (await getRiskPnl()).data || []
    else if (activeTab.value === 'drawdown') drawdownData.value = (await getRiskDrawdown()).data || []
    else if (activeTab.value === 'exposure') exposureData.value = (await getRiskExposure()).data
    else if (activeTab.value === 'alerts') alertsData.value = (await getRiskAlerts({ limit: 50 })).data || []
    else if (activeTab.value === 'tca') tcaData.value = (await getRiskTca({})).data
  } catch (e) {
    // 接口失败不能留一张空表冒充“没有风险”；给出原因和重试入口
    loadError.value = (e as Error).message || '未知错误'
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
.pnl-up { color: var(--kk-finance-up) }
.pnl-down { color: var(--kk-finance-down) }
.text-danger { color: var(--el-color-danger) }
</style>
