<template>
  <div class="page-container">
    <TitleArea title="中继概览" description="设备 / Key / 待配对 聚合统计与最近调用链路监控" :loading="loading" show-refresh @refresh="loadAll" />

    <StateBlock v-if="dashboardError" type="error" :title="`概览加载失败：${dashboardError}`">
      <el-button type="primary" @click="loadDashboard">重试</el-button>
    </StateBlock>
    <el-row v-else :gutter="16" class="stat-row">
      <el-col :span="4" v-for="s in stats" :key="s.label">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-label">{{ s.label }}</div>
          <div class="stat-value" :style="{ color: s.color }">{{ s.value }}</div>
          <div class="stat-sub">{{ s.sub }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="section-card">
      <template #header>
        <div class="card-head">
          <span>最近调用（信号 → 中继 → 同花顺 → 成交）</span>
          <el-tag size="small" type="info">{{ recentTotal }} 条</el-tag>
        </div>
      </template>
      <StateBlock v-if="callsError" type="error" :title="`最近调用加载失败：${callsError}`">
        <el-button type="primary" @click="loadCalls">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="calls" :loading="callsLoading" stripe @refresh="loadCalls">
        <template #empty>
          <el-empty description="暂无调用记录" />
        </template>
        <el-table-column type="expand">
          <template #default="{ row }">
            <pre class="raw-json">{{ JSON.stringify(row, null, 2) }}</pre>
          </template>
        </el-table-column>
        <el-table-column label="调用ID" prop="callId" width="220" show-overflow-tooltip />
        <el-table-column label="设备ID" prop="deviceId" min-width="200" show-overflow-tooltip />
        <el-table-column label="用户ID" prop="userId" width="120" />
        <el-table-column label="租户" prop="tenantId" width="140" show-overflow-tooltip />
        <el-table-column label="客户端订单号" prop="clientOrderId" min-width="200" show-overflow-tooltip />
        <el-table-column label="时间" width="180">
          <template #default="{ row }">{{ formatTime(row.createdAt || row.ts || row.timestamp) }}</template>
        </el-table-column>
      </DataTable>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { userRelayApi } from '@/api/modules/user-relay'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { formatTime } from '@/utils/relay-ui'
import { usePolling } from '@/composables/core/usePolling'

const loading = ref(false)
const dashboardError = ref('')
const callsError = ref('')
const callsLoading = ref(false)
const dashboard = ref<any>(null)
const calls = ref<any[]>([])
const recentTotal = ref(0)

const stats = computed(() => {
  const d = dashboard.value || {}
  return [
    { label: '设备总数', value: d.deviceTotal ?? '-', sub: '已登记设备', color: 'var(--el-color-primary)' },
    { label: '在线设备', value: d.deviceOnline ?? '-', sub: '状态 ONLINE', color: 'var(--el-color-success)' },
    { label: 'API Key', value: d.keyTotal ?? '-', sub: '当前租户/用户', color: 'var(--el-color-warning)' },
    { label: '待配对', value: d.pendingTotal ?? '-', sub: '未过期配对码', color: 'var(--el-color-danger)' },
    { label: 'WebSocket', value: d.wsConnections ?? '-', sub: '中继实例连接数', color: 'var(--el-color-info)' }
  ]
})

async function loadDashboard() {
  loading.value = true
  dashboardError.value = ''
  try {
    dashboard.value = (await userRelayApi.getDashboard()) as any
  } catch (e: any) {
    dashboard.value = null
    dashboardError.value = e?.response?.data?.msg || e?.message || '概览加载失败'
  } finally {
    loading.value = false
  }
}

async function loadCalls() {
  callsLoading.value = true
  callsError.value = ''
  try {
    const res = (await userRelayApi.getRecentCalls(50)) as any
    const list = res?.calls ?? res?.data?.calls ?? res?.list ?? []
    calls.value = Array.isArray(list) ? list : []
    recentTotal.value = res?.total ?? calls.value.length
  } catch (e: any) {
    calls.value = []
    recentTotal.value = 0
    callsError.value = e?.response?.data?.msg || e?.message || '最近调用加载失败'
  } finally {
    callsLoading.value = false
  }
}

async function loadAll() {
  await Promise.all([loadDashboard(), loadCalls()])
}

onMounted(loadAll)
usePolling(loadCalls, { intervalMs: 15_000 })
</script>

<style scoped lang="scss">
.stat-row {
  margin-bottom: 16px;
}
.stat-card {
  border-radius: var(--kk-radius-sm);
  text-align: center;
}
.stat-label {
  font-size: var(--kk-font-size-body);
  color: var(--el-text-color-regular);
}
.stat-value {
  font-size: var(--kk-font-size-display-sm);
  font-weight: 700;
  margin: 6px 0;
}
.stat-sub {
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
}
.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.section-card {
  border-radius: var(--kk-radius-sm);
}
.raw-json {
  margin: 0;
  padding: 8px 16px;
  font-size: var(--kk-font-size-sm);
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
