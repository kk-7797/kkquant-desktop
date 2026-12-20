<template>
  <div class="data-audit-page">
    <TitleArea title="数据审计" subtitle="数据源操作审计日志（DataAuditController /data/audit/v1）" />

    <el-card shadow="never">
      <div class="filters">
        <el-input v-model="query.operator" placeholder="操作人" clearable style="width:140px" @keyup.enter="load" />
        <el-input v-model="query.operationType" placeholder="操作类型" clearable style="width:140px" @keyup.enter="load" />
        <el-input v-model="query.sourceCode" placeholder="数据源" clearable style="width:140px" @keyup.enter="load" />
        <el-date-picker v-model="timeRange" type="datetimerange" value-format="YYYY-MM-DDTHH:mm:ss" range-separator="~" start-placeholder="开始" end-placeholder="结束" style="width:360px" />
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
      </div>

      <el-alert
        v-if="loadError"
        type="error"
        :closable="false"
        show-icon
        style="margin-bottom: 12px"
        :title="`数据审计加载失败：${loadError}`"
      >
        <el-button size="small" plain @click="load">重试</el-button>
      </el-alert>
      <DataTable v-else :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="auditId" label="ID" width="90" />
        <el-table-column prop="operator" label="操作人" width="120" />
        <el-table-column prop="operatorType" label="操作人类型" width="120" />
        <el-table-column prop="operationType" label="操作类型" width="140" />
        <el-table-column prop="sourceCode" label="数据源" width="140" />
        <el-table-column prop="operationTime" label="操作时间" width="180" />
        <el-table-column prop="traceId" label="链路ID" width="160" show-overflow-tooltip />
        <el-table-column label="操作" width="100" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">详情</el-button>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-if="!loadError" v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>

    <el-dialog v-model="detailVisible" title="审计详情" width="680px" append-to-body>
      <pre class="box">{{ detailText }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh } from '@element-plus/icons-vue'
import { dataAuditPage } from '@/api/modules/data'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'DataAuditIndex' })

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, operator: '', operationType: '', sourceCode: '' })
const timeRange = ref<[string, string] | null>(null)

const detailVisible = ref(false)
const detailText = ref('')

function errTextOf(e: unknown, fallback: string): string {
  const err = e as { response?: { data?: { msg?: string } }; message?: string } | null
  return err?.response?.data?.msg || err?.message || fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const params: any = { pageNum: query.pageNum, pageSize: query.pageSize, operator: query.operator || undefined, operationType: query.operationType || undefined, sourceCode: query.sourceCode || undefined }
    if (timeRange.value) { params.startTime = timeRange.value[0]; params.endTime = timeRange.value[1] }
    const r = await dataAuditPage(params)
    const d = (r as any)?.data?.data
    list.value = d?.records || []
    total.value = d?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errTextOf(e, '未知错误')
  } finally { loading.value = false }
}
function reset() { query.operator = ''; query.operationType = ''; query.sourceCode = ''; timeRange.value = null; load() }
function openDetail(row: any) {
  detailText.value = JSON.stringify(row, null, 2)
  detailVisible.value = true
}

onMounted(load)
</script>

<style scoped>
.data-audit-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
.box { background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); max-height: 460px; overflow: auto; white-space: pre-wrap; }
</style>
