<template>
  <div class="data-sync-page">
    <TitleArea title="数据同步" subtitle="数据源同步任务与执行状态（DataSyncController /data/sync/v1）" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>同步任务</span>
          <el-button type="primary" size="small" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        </div>
      </template>
      <div class="filters">
        <el-input v-model="query.sourceCode" placeholder="数据源编码" clearable style="width:160px" @keyup.enter="load" />
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`同步任务加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="sourceCode" label="数据源" min-width="160" />
        <el-table-column prop="sourceName" label="名称" min-width="160" />
        <el-table-column prop="category" label="类别" width="100" />
        <el-table-column prop="lifecycleStatus" label="生命周期" width="120">
          <template #default="{ row }"><el-tag size="small">{{ row.lifecycleStatus || '-' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="healthStatus" label="健康" width="100">
          <template #default="{ row }"><el-tag :type="row.healthStatus === 'UP' ? 'success' : row.healthStatus === 'DOWN' ? 'danger' : 'info'" size="small">{{ row.healthStatus || '-' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="lastCheckTime" label="最近检测" width="180" />
        <el-table-column label="操作" width="120" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="success" size="small" @click="execute(row)">执行同步</el-button>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </el-card>

    <el-card shadow="never" class="mt">
      <template #header><span>实时同步状态</span></template>
      <StateBlock v-if="statusError" type="error" :title="`实时同步状态加载失败：${statusError}`">
        <el-button type="primary" @click="loadStatus">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="statusList" :loading="statusLoading" stripe>
        <el-table-column prop="sourceCode" label="数据源" min-width="160" />
        <el-table-column prop="sourceName" label="名称" min-width="160" />
        <el-table-column prop="lifecycleStatus" label="生命周期" width="120" />
        <el-table-column prop="healthStatus" label="健康" width="100">
          <template #default="{ row }"><el-tag :type="row.healthStatus === 'UP' ? 'success' : row.healthStatus === 'DOWN' ? 'danger' : 'info'" size="small">{{ row.healthStatus || '-' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="lastCheckTime" label="最近检测" width="180" />
      </DataTable>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { syncTaskPage, syncExecute, syncStatus } from '@/api/modules/data'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'DataSyncIndex' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, sourceCode: '' })

const statusLoading = ref(false)
const statusError = ref('')
const statusList = ref<any[]>([])

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const r = await syncTaskPage({ pageNum: query.pageNum, pageSize: query.pageSize, sourceCode: query.sourceCode || undefined })
    const d = (r as any)?.data?.data
    list.value = d?.records || []
    total.value = d?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errText(e, '同步任务加载失败')
  } finally { loading.value = false }
}
async function loadStatus() {
  statusLoading.value = true
  statusError.value = ''
  try {
    const r = await syncStatus()
    statusList.value = (r as any)?.data?.data || []
  } catch (e) {
    statusList.value = []
    statusError.value = errText(e, '实时同步状态加载失败')
  } finally { statusLoading.value = false }
}
async function execute(row: any) {
  try {
    const r = await syncExecute(row.sourceCode)
    ElMessage.success('已提交同步任务：' + ((r as any)?.data?.data || ''))
  } catch (e) {
    ElMessage.error(errText(e, '提交同步任务失败'))
  }
}

onMounted(() => { load(); loadStatus() })
</script>

<style scoped>
.data-sync-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
.mt { margin-top: 16px; }
</style>
