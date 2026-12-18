<template>
  <div class="page-container">
    <PageHeader title="数据中心监控" description="Nacos 注册中心服务实例状态" />

    <PageCard>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column label="服务ID" prop="id" min-width="200" show-overflow-tooltip />
        <el-table-column label="服务名" prop="name" min-width="200" show-overflow-tooltip />
        <el-table-column label="实例数" prop="instances" width="110" />
        <el-table-column label="健康状态" width="130">
          <template #default="{ row }">
            <StatusTag :status="String(row.healthStatus)" :map="HEALTH_MAP" />
          </template>
        </el-table-column>
        <el-table-column label="运行时长" prop="uptime" min-width="160" show-overflow-tooltip />
        <el-table-column label="操作" width="120" fixed="right">
          <template #default="{ row }">
            <el-button link type="danger" :disabled="row.healthStatus !== 'UP'" @click="offline(row)">下线</el-button>
          </template>
        </el-table-column>
      </DataTable>
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import { listServices, offlineService } from '@/api/modules/monitor'
import { unwrapApi } from '@/utils/api-response'

interface ServiceRow {
  id?: string
  name?: string
  instances?: number
  healthStatus?: string
  uptime?: string
}
interface ServicePage {
  records?: ServiceRow[]
  list?: ServiceRow[]
}

const HEALTH_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  UP: { text: '在线', tone: 'ok' },
  DOWN: { text: '下线', tone: 'error' },
}

const loading = ref(false)
const list = ref<ServiceRow[]>([])

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  const resp = (e as { response?: { data?: { msg?: string } } })?.response?.data
  if (resp?.msg) return resp.msg
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  try {
    const res = await listServices()
    const body = unwrapApi<ServiceRow[] | ServicePage>(res)
    list.value = Array.isArray(body) ? body : body?.records || body?.list || []
  } catch (e) {
    list.value = []
    ElMessage.error('服务列表加载失败：' + errTextOf(e, '未知错误'))
  } finally {
    loading.value = false
  }
}

async function offline(row: unknown) {
  const r = row as ServiceRow
  try {
    await ElMessageBox.confirm(`确认下线服务 ${r.name}？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    await offlineService(r.id!)
    ElMessage.success('已下线')
    await load()
  } catch (e) {
    ElMessage.error('下线失败：' + errTextOf(e, '未知错误'))
  }
}

onMounted(load)
</script>
