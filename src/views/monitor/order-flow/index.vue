<template>
  <div class="page-container">
    <TitleArea title="订单流监控" description="委托流水与成交回报审计视图" :loading="loading" show-refresh @refresh="load" />

    <el-card shadow="never" class="section-card">
      <el-tabs v-model="activeTab" @tab-change="onTabChange">
        <el-tab-pane label="委托流水" name="order" />
        <el-tab-pane label="成交回报" name="fill" />
      </el-tabs>

      <div class="filters">
        <el-input v-model="keyword" placeholder="代码 / 实例ID / 信号ID" clearable style="width: 260px" @keyup.enter="reload" @clear="reload" />
        <el-button type="primary" @click="reload">查询</el-button>
      </div>

      <el-table :data="list" v-loading="loading" stripe>
        <template v-if="activeTab === 'order'">
          <el-table-column label="委托ID" prop="orderLogId" min-width="200" show-overflow-tooltip />
          <el-table-column label="信号ID" prop="signalId" min-width="180" show-overflow-tooltip />
          <el-table-column label="标的" prop="symbol" width="120" />
          <el-table-column label="方向" prop="action" width="90" />
          <el-table-column label="价格" prop="price" width="110" />
          <el-table-column label="数量" prop="quantity" width="110" />
          <el-table-column label="成交价" prop="filledPrice" width="110" />
          <el-table-column label="成交数量" prop="filledQuantity" width="110" />
          <el-table-column label="状态" width="110">
            <template #default="{ row }"><el-tag size="small" :type="statusType(row.status)">{{ row.status || '-' }}</el-tag></template>
          </el-table-column>
          <el-table-column label="时间" min-width="170">
            <template #default="{ row }">{{ formatTime(row.createTime) }}</template>
          </el-table-column>
        </template>
        <template v-else>
          <el-table-column label="成交ID" prop="fillId" min-width="200" show-overflow-tooltip />
          <el-table-column label="委托ID" prop="orderLogId" min-width="200" show-overflow-tooltip />
          <el-table-column label="标的" prop="symbol" width="120" />
          <el-table-column label="方向" prop="action" width="90" />
          <el-table-column label="成交价" prop="fillPrice" width="110" />
          <el-table-column label="成交数量" prop="fillQuantity" width="110" />
          <el-table-column label="手续费" prop="commission" width="110" />
          <el-table-column label="成交时间" min-width="170">
            <template #default="{ row }">{{ formatTime(row.fillTime) }}</template>
          </el-table-column>
        </template>
        <template #empty>
          <el-empty description="暂无数据" />
        </template>
      </el-table>

      <el-pagination
        class="pager"
        layout="total, sizes, prev, pager, next"
        :total="total"
        :page-size="pageSize"
        :current-page="pageNum"
        :page-sizes="[10, 20, 50]"
        @size-change="(s: number) => { pageSize = s; pageNum = 1; load() }"
        @current-change="(p: number) => { pageNum = p; load() }"
      />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import { formatTime } from '@/utils/relay-ui'
import { listOrderLogs, listFillLogs } from '@/api/modules/quant-trade-flow'

const loading = ref(false)
const activeTab = ref<'order' | 'fill'>('order')
const list = ref<any[]>([])
const total = ref(0)
const pageNum = ref(1)
const pageSize = ref(20)
const keyword = ref('')

function statusType(s?: string) {
  if (!s) return 'info'
  if (/fail|reject|cancel/i.test(s)) return 'danger'
  if (/success|filled|done/i.test(s)) return 'success'
  return 'warning'
}

async function load() {
  loading.value = true
  try {
    const params: Record<string, unknown> = { pageNum: pageNum.value, pageSize: pageSize.value }
    if (keyword.value) {
      params.symbol = keyword.value
      params.instanceId = keyword.value
      params.signalId = keyword.value
    }
    const res: any =
      activeTab.value === 'order' ? await listOrderLogs(params) : await listFillLogs(params)
    const body = res?.data?.data ?? {}
    list.value = body?.records ?? []
    total.value = body?.total ?? list.value.length
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '订单流加载失败')
  } finally {
    loading.value = false
  }
}

function onTabChange() {
  pageNum.value = 1
  load()
}
function reload() {
  pageNum.value = 1
  load()
}

onMounted(load)
</script>

<style scoped lang="scss">
.section-card {
  border-radius: var(--kk-radius-sm);
}
.filters {
  display: flex;
  gap: 12px;
  margin-bottom: 12px;
}
.pager {
  margin-top: 16px;
  justify-content: flex-end;
}
</style>
