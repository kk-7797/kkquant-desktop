<template>
  <div class="test-report-page">
    <TitleArea title="测试报告" subtitle="自测执行报告与修复记录查阅（SysAutoTestController /report /fix-record）" />

    <el-card shadow="never">
      <div class="filters">
        <el-input v-model="query.taskId" placeholder="任务ID" clearable style="width:140px" @keyup.enter="load" />
        <el-select v-model="query.status" placeholder="状态" clearable style="width:140px">
          <el-option label="SUCCESS" value="SUCCESS" /><el-option label="FAIL" value="FAIL" /><el-option label="RUNNING" value="RUNNING" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
      </div>

      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="runId" label="运行ID" width="90" />
        <el-table-column prop="taskId" label="任务ID" width="90" />
        <el-table-column prop="status" label="状态" width="110">
          <template #default="{ row }">
            <el-tag :type="row.status === 'SUCCESS' ? 'success' : row.status === 'FAIL' ? 'danger' : 'warning'" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="创建时间" width="160" />
        <el-table-column label="操作" width="120" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openReport(row)">查看报告</el-button>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>

    <el-dialog v-model="reportVisible" title="测试报告详情" width="760px" append-to-body>
      <el-skeleton v-if="loadingDetail" :rows="8" animated />
      <template v-else>
        <el-descriptions :column="2" border size="small" class="mb">
          <el-descriptions-item label="运行ID">{{ detail.runId }}</el-descriptions-item>
          <el-descriptions-item label="任务ID">{{ detail.taskId }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="detail.status === 'SUCCESS' ? 'success' : detail.status === 'FAIL' ? 'danger' : 'warning'" size="small">{{ detail.status }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ detail.createTime }}</el-descriptions-item>
        </el-descriptions>

        <h4 class="section-title">报告内容</h4>
        <pre class="box">{{ reportText || '无报告' }}</pre>

        <h4 class="section-title">修复记录（{{ fixRecords.length }}）</h4>
        <DataTable :data="fixRecords" :loading="false" stripe>
          <el-table-column prop="fixId" label="ID" width="80" />
          <el-table-column prop="issueDesc" label="问题描述" min-width="200" show-overflow-tooltip />
          <el-table-column prop="fixAction" label="修复动作" min-width="200" show-overflow-tooltip />
          <el-table-column prop="status" label="状态" width="100">
            <template #default="{ row }"><el-tag size="small">{{ row.status || '-' }}</el-tag></template>
          </el-table-column>
        </DataTable>
      </template>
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

defineOptions({ name: 'TestReportIndex' })

const loading = ref(false)
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, taskId: '', status: '' })

const reportVisible = ref(false)
const loadingDetail = ref(false)
const detail = ref<any>({})
const reportText = ref('')
const fixRecords = ref<any[]>([])

async function load() {
  loading.value = true
  try {
    const r = await autoTestRunPage({ pageNum: query.pageNum, pageSize: query.pageSize, taskId: query.taskId ? Number(query.taskId) : undefined, status: query.status || undefined })
    const d = (r as any)?.data?.data
    list.value = d?.records || []
    total.value = d?.total ?? list.value.length
  } finally { loading.value = false }
}

async function openReport(row: any) {
  detail.value = row
  reportText.value = ''
  fixRecords.value = []
  loadingDetail.value = true
  reportVisible.value = true
  try {
    const [rep, fix] = await Promise.all([getAutoTestReportByRun(row.runId), listAutoTestFixRecords(row.runId)])
    const repData = (rep as any)?.data?.data
    reportText.value = repData ? JSON.stringify(repData, null, 2) : '无报告'
    fixRecords.value = (fix as any)?.data?.data || []
  } catch (e: any) {
    reportText.value = '加载失败：' + (e?.message || e)
  } finally { loadingDetail.value = false }
}

onMounted(load)
</script>

<style scoped>
.test-report-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
.mb { margin-bottom: 16px; }
.section-title { margin: 12px 0 8px; font-size: var(--kk-font-size-base); color: var(--el-text-color-primary); }
.box { background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); max-height: 320px; overflow: auto; white-space: pre-wrap; }
</style>
