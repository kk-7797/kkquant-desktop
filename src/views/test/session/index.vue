<template>
  <div class="test-session-page">
    <TitleArea title="测试运行" subtitle="自测执行会话与运行记录（SysAutoTestController /run）" />

    <el-card shadow="never">
      <div class="filters">
        <el-input v-model="query.taskId" placeholder="任务ID" clearable style="width:140px" @keyup.enter="load" />
        <el-select v-model="query.status" placeholder="状态" clearable style="width:140px">
          <el-option label="RUNNING" value="RUNNING" /><el-option label="SUCCESS" value="SUCCESS" /><el-option label="FAIL" value="FAIL" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
      </div>

      <el-alert
        v-if="loadError"
        type="error"
        :closable="false"
        show-icon
        style="margin-bottom: 12px"
        :title="`测试运行记录加载失败：${loadError}`"
      >
        <el-button size="small" plain @click="load">重试</el-button>
      </el-alert>
      <DataTable v-else :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="runId" label="运行ID" width="90" />
        <el-table-column prop="taskId" label="任务ID" width="90" />
        <el-table-column prop="status" label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="row.status === 'SUCCESS' ? 'success' : row.status === 'FAIL' ? 'danger' : 'warning'" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="triggerSource" label="触发来源" width="120" />
        <el-table-column prop="createTime" label="创建时间" width="160" />
        <el-table-column prop="updateTime" label="更新时间" width="160" />
        <el-table-column label="操作" width="120" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openReport(row)">查看报告</el-button>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-if="!loadError" v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>

    <el-dialog v-model="reportVisible" title="执行报告与修复记录" width="720px" append-to-body>
      <el-skeleton v-if="reportLoading" :rows="8" animated />
      <pre v-else class="box">{{ reportText || '无报告' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { autoTestRunPage, getAutoTestReportByRun, listAutoTestFixRecords } from '@/api/modules/test'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'TestSessionIndex' })

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, taskId: '', status: '' })

const reportVisible = ref(false)
const reportLoading = ref(false)
const reportText = ref('')

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const r = await autoTestRunPage({ pageNum: query.pageNum, pageSize: query.pageSize, taskId: query.taskId ? Number(query.taskId) : undefined, status: query.status || undefined })
    const d = (r as any)?.data?.data
    list.value = d?.records || []
    total.value = d?.total ?? list.value.length
  } catch (e: any) {
    list.value = []
    total.value = 0
    loadError.value = e?.response?.data?.msg || e?.message || '未知错误'
  } finally { loading.value = false }
}

async function openReport(row: any) {
  reportText.value = ''
  reportLoading.value = true
  reportVisible.value = true
  try {
    const [rep, fix] = await Promise.all([getAutoTestReportByRun(row.runId), listAutoTestFixRecords(row.runId)])
    reportText.value = JSON.stringify({ report: (rep as any)?.data?.data, fixRecords: (fix as any)?.data?.data }, null, 2)
  } catch (e: any) {
    reportText.value = '加载失败：' + (e?.message || e)
  } finally { reportLoading.value = false }
}

onMounted(load)
</script>

<style scoped>
.test-session-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
.box { background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); max-height: 460px; overflow: auto; white-space: pre-wrap; }
</style>
