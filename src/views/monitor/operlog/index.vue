<template>
  <div class="operlog-page">
    <TitleArea title="操作日志" subtitle="系统操作审计：模块、操作类型、执行时长与结果" />

    <!-- 汇总卡：日志总数来自接口 total，成功/失败/耗时按当前页实时聚合 -->
    <div class="summary-grid">
      <StatCard label="日志总数" :value="total" unit="条" :decimals="0" />
      <StatCard label="本页成功" :value="pageSuccess" unit="条" status="success" :decimals="0" />
      <StatCard label="本页失败" :value="pageFail" unit="条" :status="pageFail ? 'danger' : 'neutral'" :decimals="0" />
      <StatCard label="本页平均耗时" :value="avgExecutionMs" unit="ms" :decimals="1" />
    </div>

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>操作日志</span>
          <div class="head-actions">
            <el-button size="small" :icon="Delete" type="danger" plain :disabled="!selection.length" @click="batchDelete">删除</el-button>
            <el-button size="small" :icon="Delete" plain @click="clean">清空</el-button>
          </div>
        </div>
      </template>

      <div class="filters">
        <el-input v-model="query.operation" placeholder="操作类型" clearable style="width: 160px" @keyup.enter="load" />
        <el-select v-model="query.success" placeholder="状态" clearable style="width: 120px" @change="load">
          <el-option label="成功" :value="1" />
          <el-option label="失败" :value="0" />
        </el-select>
        <el-date-picker v-model="dateRange" type="daterange" value-format="YYYY-MM-DD" range-separator="~" start-placeholder="开始" end-placeholder="结束" style="width: 260px" />
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`操作日志加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="list" :loading="loading" stripe @refresh="load" @selection-change="(rows:any[]) => selection = rows">
        <el-table-column type="selection" width="45" />
        <el-table-column prop="logId" label="ID" width="80" />
        <el-table-column prop="module" label="模块" width="140" show-overflow-tooltip />
        <el-table-column prop="operation" label="操作类型" width="120" />
        <el-table-column prop="username" label="操作人" width="130" />
        <el-table-column prop="ip" label="IP" width="130" />
        <el-table-column prop="requestMethod" label="请求方式" width="90" align="center" />
        <el-table-column prop="executionTime" label="耗时(ms)" width="100" align="right" />
        <el-table-column prop="status" label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="row.status === 0 ? 'success' : 'danger'" size="small">{{ row.status === 0 ? '成功' : '失败' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="errorMsg" label="错误信息" min-width="160" show-overflow-tooltip />
        <el-table-column prop="operTime" label="操作时间" width="180" />
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Search, Refresh, Delete } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { ElMessageBox } from 'element-plus'
import { listOperlog, deleteOperlog, cleanOperlog } from '@/api/modules/monitor'
import TitleArea from '@/components/business/TitleArea.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatCard from '@/components/business/StatCard.vue'

defineOptions({ name: 'MonitorOperlog' })

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const selection = ref<any[]>([])
const dateRange = ref<[string, string] | null>(null)
const query = reactive({ pageNum: 1, pageSize: 15, operation: '', success: undefined as number | undefined })
const pageSuccess = computed(() => list.value.filter((r) => r?.status === 0).length)
const pageFail = computed(() => list.value.filter((r) => r?.status !== 0).length)
const avgExecutionMs = computed(() => {
  const nums = list.value.map((r) => Number(r?.executionTime)).filter((n) => Number.isFinite(n))
  return nums.length ? Math.round(nums.reduce((a, b) => a + b, 0) / nums.length * 10) / 10 : null
})

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await listOperlog({
      pageNum: query.pageNum, pageSize: query.pageSize,
      operation: query.operation || undefined, success: query.success,
      beginTime: dateRange.value?.[0], endTime: dateRange.value?.[1]
    })
    const data = (res as any)?.data?.data
    list.value = data?.records || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    selection.value = []
    loadError.value = errTextOf(e, '未知错误')
    ElMessage.error('操作日志加载失败：' + loadError.value)
  } finally { loading.value = false }
}
function reset() {
  query.operation = ''; query.success = undefined; dateRange.value = null
  load()
}
async function batchDelete() {
  const ids = selection.value.map((r) => r.logId).join(',')
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selection.value.length} 条记录？`, '提示', { type: 'warning' })
    await deleteOperlog(ids)
    ElMessage.success('删除成功')
    await load()
  } catch { /* cancel */ }
}
async function clean() {
  try {
    await ElMessageBox.confirm('确认清空全部操作日志？', '提示', { type: 'warning' })
    await cleanOperlog()
    ElMessage.success('已清空')
    await load()
  } catch { /* cancel */ }
}

onMounted(load)
</script>

<style scoped>
.operlog-page { padding: 20px; }
.summary-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--kk-spacing-md); margin-bottom: var(--kk-spacing-md); }
@media (max-width: 1100px) { .summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.head-actions { display: flex; gap: 8px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
