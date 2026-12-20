<template>
  <div class="schedule-page">
    <TitleArea title="调度概览" subtitle="基于 sys_job 的定时任务调度总览（cron 配置与状态分布）" />

    <el-alert
      v-if="loadError"
      type="error"
      :closable="false"
      show-icon
      style="margin-bottom: 16px"
      :title="`调度概览加载失败：${loadError}`"
    >
      <el-button size="small" plain @click="load">重试</el-button>
    </el-alert>
    <template v-else>
    <div class="stats">
      <el-card shadow="never" v-for="s in stats" :key="s.label">
        <div class="stat">
          <div class="num">{{ s.value }}</div>
          <div class="label">{{ s.label }}</div>
        </div>
      </el-card>
    </div>

    <el-card shadow="never" style="margin-top:16px">
      <template #header>
        <div class="card-head">
          <span>调度任务列表</span>
          <el-button size="small" :icon="Refresh" @click="load">刷新</el-button>
        </div>
      </template>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="jobId" label="ID" width="80" />
        <el-table-column prop="jobName" label="任务名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="jobGroup" label="分组" width="120" />
        <el-table-column prop="cronExpression" label="Cron 表达式" min-width="160" />
        <el-table-column prop="misfirePolicy" label="错失策略" width="140" />
        <el-table-column prop="concurrent" label="并发" width="80">
          <template #default="{ row }">{{ row.concurrent === '1' ? '禁止' : '允许' }}</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }"><el-tag :type="row.status === 0 ? 'success' : 'info'" size="small">{{ row.status === 0 ? '正常' : '暂停' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="nextTriggerTip" label="说明" min-width="160" show-overflow-tooltip />
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { getJobPage } from '@/api/modules/scheduler'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'SchedulerSchedule' })

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15 })

const stats = computed(() => [
  { label: '任务总数', value: total.value },
  { label: '运行中', value: list.value.filter(j => j.status === 0).length },
  { label: '已暂停', value: list.value.filter(j => j.status === 1).length }
])

function errTextOf(e: unknown, fallback: string): string {
  const err = e as { response?: { data?: { msg?: string } }; message?: string } | null
  return err?.response?.data?.msg || err?.message || fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getJobPage({ pageNum: query.pageNum, pageSize: query.pageSize })
    const data = (res as any)?.data?.data
    list.value = (data?.records || []).map((j: any) => ({ ...j, nextTriggerTip: j.triggerType === 'CRON' ? '按 Cron 周期触发' : '手动/触发' }))
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errTextOf(e, '未知错误')
  } finally { loading.value = false }
}
onMounted(load)
</script>

<style scoped>
.schedule-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.stats { display: flex; gap: 16px; }
.stats .el-card { flex: 1; }
.stat { text-align: center; }
.stat .num { font-size: var(--kk-font-size-display-sm); font-weight: 600; color: var(--el-color-primary); }
.stat .label { color: var(--el-text-color-secondary); margin-top: 4px; }
</style>
