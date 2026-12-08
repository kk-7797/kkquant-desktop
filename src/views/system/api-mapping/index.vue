<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="API映射管理" />
    <!-- 统计卡片 -->
    <el-card shadow="hover" class="stat-card">
      <div class="stat-content">
        <el-icon class="stat-icon" :size="40" color="#409eff" aria-hidden="true"><DataLine /></el-icon>
        <div class="stat-info">
          <div class="stat-label">API映射总数</div>
          <div class="stat-value">{{ totalCount }}</div>
        </div>
      </div>
    </el-card>
    <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
      <el-form-item label="服务名称">
        <el-input v-model="queryParams.serviceName" placeholder="请输入" clearable style="width:180px" :aria-label="'服务名称'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="API路径">
        <el-input v-model="queryParams.apiPath" placeholder="请输入" clearable style="width:200px" :aria-label="'API路径'" @keyup.enter="handleQuery" />
      </el-form-item>
    </SearchArea>
    <!-- 表格（含操作栏 + 骨架屏） -->
    <DataTable
      :data="tableData"
      :loading="loading"
      stripe
      @refresh="loadData"
    >
      <template #toolbar>
        <el-button type="primary" :icon="Refresh" :loading="syncLoading" @click="handleSyncAll">同步全部</el-button>
        <el-button type="danger" :icon="Delete" @click="handleClearAll">清除全部</el-button>
      </template>
      <el-table-column label="ID" prop="id" width="80" align="center" />
      <el-table-column label="服务名称" prop="serviceName" width="160" show-overflow-tooltip />
      <el-table-column label="API路径" prop="apiPath" min-width="220" show-overflow-tooltip />
      <el-table-column label="HTTP方法" width="110" align="center">
        <template #default="{ row }">
          <el-tag :type="getMethodType(row.httpMethod)" size="small">{{ row.httpMethod }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="控制器类" prop="controllerClass" min-width="260" show-overflow-tooltip />
      <el-table-column label="方法名" prop="methodName" width="150" show-overflow-tooltip />
      <el-table-column label="所需权限" prop="requiredPermission" min-width="180" show-overflow-tooltip />
      <el-table-column label="创建时间" prop="createTime" width="170" />
      <el-table-column label="操作" width="170" align="center" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" :loading="row._syncing" @click="handleSyncByService(row)">按服务同步</el-button>
          <el-button link type="danger" @click="handleDelete(row)">删除</el-button>
        </template>
      </el-table-column>
    </DataTable>
    <pagination-bar
      v-model:current-page="queryParams.pageNum"
      v-model:page-size="queryParams.pageSize"
      :total="total"
      @change="handlePageChange"
    />
  </div>
</template>
<script setup lang="ts">
import { ref, reactive } from 'vue'
import { Refresh, Delete, DataLine } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import request from '@/api/base'

defineOptions({ name: 'SysApiMappingIndex' })

interface ApiMapping {
  id?: number
  serviceName: string
  apiPath: string
  httpMethod: string
  controllerClass: string
  methodName: string
  requiredPermission?: string
  createTime?: string
  updateTime?: string
}

const loading = ref(false)
const syncLoading = ref(false)
const tableData = ref<(ApiMapping & { _syncing?: boolean })[]>([])
const allData = ref<ApiMapping[]>([])
const total = ref(0)
const totalCount = ref(0)
const queryParams = reactive({
  pageNum: 1,
  pageSize: 20,
  serviceName: '',
  apiPath: ''
})

function getMethodType(method: string) {
  const m = (method || '').toUpperCase()
  return ({ GET: 'success', POST: 'primary', PUT: 'warning', DELETE: 'danger' } as Record<string, any>)[m] || 'info'
}

function extractCount(data: any): number {
  if (data == null) return 0
  if (typeof data === 'number') return data
  return data.count ?? 0
}

async function loadData() {
  loading.value = true
  try {
    const res = await request.get('/system/api-mapping/list', {
      params: { serviceName: queryParams.serviceName, apiPath: queryParams.apiPath }
    })
    if (res.data?.code === 200) {
      allData.value = res.data.data || []
      total.value = allData.value.length
      slicePage()
    }
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '获取API映射列表失败')
  } finally {
    loading.value = false
  }
}

function slicePage() {
  const start = (queryParams.pageNum - 1) * queryParams.pageSize
  tableData.value = allData.value.slice(start, start + queryParams.pageSize)
}

function handlePageChange() {
  slicePage()
}

async function loadCount() {
  try {
    const res = await request.get('/system/api-mapping/count')
    if (res.data?.code === 200) {
      totalCount.value = extractCount(res.data.data)
    }
  } catch {
    /* ignore */
  }
}

function handleQuery() {
  queryParams.pageNum = 1
  loadData()
}

function resetQuery() {
  Object.assign(queryParams, { pageNum: 1, pageSize: 20, serviceName: '', apiPath: '' })
  loadData()
}

function handleSyncAll() {
  ElMessageBox.confirm('确认同步全部API映射到Redis吗？', '提示', { type: 'warning' })
    .then(async () => {
      syncLoading.value = true
      try {
        const res = await request.post('/system/api-mapping/sync')
        if (res.data?.code === 200) {
          ElMessage.success(`同步成功，共 ${extractCount(res.data.data)} 条`)
          loadCount()
          loadData()
        }
      } catch (e: unknown) {
        ElMessage.error(e instanceof Error ? e.message : '同步失败')
      } finally {
        syncLoading.value = false
      }
    })
    .catch(() => {})
}

function handleClearAll() {
  ElMessageBox.confirm('确认清除全部API映射吗？此操作不可逆！', '警告', { type: 'warning' })
    .then(async () => {
      try {
        const res = await request.delete('/system/api-mapping')
        if (res.data?.code === 200) {
          ElMessage.success('清除成功')
          loadCount()
          loadData()
        }
      } catch (e: unknown) {
        ElMessage.error(e instanceof Error ? e.message : '清除失败')
      }
    })
    .catch(() => {})
}

function handleSyncByService(row: any) {
  ElMessageBox.confirm(`确认同步服务「${row.serviceName}」的API映射吗？`, '提示', { type: 'warning' })
    .then(async () => {
      row._syncing = true
      try {
        const res = await request.post(`/system/api-mapping/sync/${row.serviceName}`)
        if (res.data?.code === 200) {
          ElMessage.success(`同步成功，共 ${extractCount(res.data.data)} 条`)
          loadCount()
          loadData()
        }
      } catch (e: unknown) {
        ElMessage.error(e instanceof Error ? e.message : '同步失败')
      } finally {
        row._syncing = false
      }
    })
    .catch(() => {})
}

function handleDelete(row: any) {
  ElMessageBox.confirm(`确认删除服务「${row.serviceName}」的全部API映射吗？`, '警告', { type: 'warning' })
    .then(async () => {
      try {
        const res = await request.delete(`/system/api-mapping/${row.serviceName}`)
        if (res.data?.code === 200) {
          ElMessage.success('删除成功')
          loadCount()
          loadData()
        }
      } catch (e: unknown) {
        ElMessage.error(e instanceof Error ? e.message : '删除失败')
      }
    })
    .catch(() => {})
}

loadCount()
loadData()
</script>
<style scoped>
.page-container { padding: 20px; }
.stat-card { margin-bottom: 16px; }
.stat-content { display: flex; align-items: center; gap: 16px; }
.stat-icon { flex-shrink: 0; }
.stat-info { display: flex; flex-direction: column; }
.stat-label { font-size: var(--kk-font-size-base); color: var(--el-text-color-secondary); }
.stat-value { font-size: var(--kk-font-size-display-sm); font-weight: 600; color: var(--el-text-color-primary); line-height: 1.2; }
</style>
