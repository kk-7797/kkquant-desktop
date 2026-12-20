<template>
  <div class="data-mcp-page">
    <TitleArea title="MCP 数据源" subtitle="关联 MCP Server 的数据源视图（复用 /data/source/v1，category=MCP）" />

    <el-alert type="info" :closable="false" show-icon class="mb">
      MCP Server 的注册与管理在「系统管理 / MCP 服务」中维护。本页展示已关联 MCP 的数据源（按 category=MCP 过滤），便于从数据视角核查接入状态。
    </el-alert>

    <el-card shadow="never">
      <div class="filters">
        <el-input v-model="query.sourceName" placeholder="数据源名称" clearable style="width:160px" @keyup.enter="load" />
        <el-select v-model="query.lifecycleStatus" placeholder="生命周期" clearable style="width:140px">
          <el-option label="DRAFT" value="DRAFT" /><el-option label="TESTING" value="TESTING" />
          <el-option label="ACTIVE" value="ACTIVE" /><el-option label="DEGRADED" value="DEGRADED" />
          <el-option label="RETIRED" value="RETIRED" /><el-option label="REJECTED" value="REJECTED" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
      </div>

      <el-alert
        v-if="loadError"
        type="error"
        :closable="false"
        show-icon
        style="margin-bottom: 12px"
        :title="`MCP 数据源加载失败：${loadError}`"
      >
        <el-button size="small" plain @click="load">重试</el-button>
      </el-alert>
      <DataTable v-else :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="sourceCode" label="编码" min-width="160" />
        <el-table-column prop="sourceName" label="名称" min-width="160" />
        <el-table-column prop="mcpServerId" label="MCP Server" width="140" />
        <el-table-column prop="transport" label="传输" width="100" />
        <el-table-column prop="endpoint" label="端点" min-width="200" show-overflow-tooltip />
        <el-table-column prop="lifecycleStatus" label="生命周期" width="120">
          <template #default="{ row }"><el-tag size="small">{{ row.lifecycleStatus || '-' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="healthStatus" label="健康" width="100">
          <template #default="{ row }"><el-tag :type="row.healthStatus === 'UP' ? 'success' : row.healthStatus === 'DOWN' ? 'danger' : 'info'" size="small">{{ row.healthStatus || '-' }}</el-tag></template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-if="!loadError" v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh } from '@element-plus/icons-vue'
import { dataSourcePage } from '@/api/modules/data'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'DataMcpIndex' })

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, sourceName: '', lifecycleStatus: '' })

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const r = await dataSourcePage({
      pageNum: query.pageNum, pageSize: query.pageSize,
      sourceName: query.sourceName || undefined,
      category: 'MCP',
      lifecycleStatus: query.lifecycleStatus || undefined
    })
    const d = (r as any)?.data?.data
    list.value = d?.records || []
    total.value = d?.total ?? list.value.length
  } catch (e: any) {
    list.value = []
    total.value = 0
    loadError.value = e?.response?.data?.msg || e?.message || '未知错误'
  } finally { loading.value = false }
}
function reset() { query.sourceName = ''; query.lifecycleStatus = ''; load() }

onMounted(load)
</script>

<style scoped>
.data-mcp-page { padding: 20px; }
.mb { margin-bottom: 16px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
