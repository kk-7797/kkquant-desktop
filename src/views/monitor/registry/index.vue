<template>
  <div class="registry-page">
    <TitleArea title="服务注册中心" subtitle="基于 Nacos 的服务注册与实例健康监控（自动适配 2.x / 3.x）" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>已注册服务</span>
          <el-button size="small" :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
        </div>
      </template>

      <StateBlock v-if="errorMsg" type="error" :title="`服务注册中心加载失败：${errorMsg}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="name" label="服务名称" min-width="220" show-overflow-tooltip />
        <el-table-column prop="instances" label="实例数" width="100" />
        <el-table-column prop="healthStatus" label="健康状态" width="130">
          <template #default="{ row }">
            <el-tag :type="healthType(row.healthStatus)" size="small" effect="dark">
              {{ row.healthStatus || 'UNKNOWN' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="uptime" label="运行时长(ms)" width="130" />
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="viewDetail(row)">详情</el-button>
            <el-popconfirm title="确认将该服务所有实例下线？" @confirm="offline(row)">
              <template #reference><el-button link type="danger" size="small">下线</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
    </el-card>

    <el-dialog v-model="detailVisible" title="服务详情" width="460px">
      <el-descriptions :column="1" border v-if="detail">
        <el-descriptions-item label="服务ID">{{ detail.id }}</el-descriptions-item>
        <el-descriptions-item label="名称">{{ detail.name }}</el-descriptions-item>
        <el-descriptions-item label="健康状态">{{ detail.healthStatus }}</el-descriptions-item>
        <el-descriptions-item label="实例数">{{ detail.instances }}</el-descriptions-item>
        <el-descriptions-item label="运行时长">{{ detail.uptime }} ms</el-descriptions-item>
      </el-descriptions>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listServices, getService, offlineService } from '@/api/modules/monitor'
import TitleArea from '@/components/business/TitleArea.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import DataTable from '@/components/business/DataTable.vue'

defineOptions({ name: 'MonitorRegistry' })

const loading = ref(false)
const list = ref<any[]>([])
const errorMsg = ref('')
const detailVisible = ref(false)
const detail = ref<any>(null)

function healthType(s: string) {
  if (s === 'UP') return 'success'
  if (s === 'DOWN') return 'danger'
  return 'info'
}

async function load() {
  loading.value = true
  errorMsg.value = ''
  try {
    const res = await listServices()
    const data = (res as any)?.data?.data
    if (Array.isArray(data)) {
      list.value = data
    } else {
      // 后端返回 R.error 时 data 为 null，附带 message
      list.value = []
      errorMsg.value = (res as any)?.data?.msg || '获取服务列表失败'
    }
  } catch (e: any) {
    // 拦截器对业务错误会抛异常（如 code:500），需在此兜底，
    // 否则异常会冒泡到 App ErrorBoundary 导致整页崩溃，而非展示友好告警
    list.value = []
    errorMsg.value = e?.msg || e?.message || '获取服务列表失败，请稍后重试'
  } finally { loading.value = false }
}
async function viewDetail(row: any) {
  try {
    const res = await getService(row.id)
    detail.value = (res as any)?.data?.data || row
    detailVisible.value = true
  } catch (e: any) {
    ElMessage.error(e?.message || '服务详情加载失败')
  }
}
async function offline(row: any) {
  try {
    await offlineService(row.id)
    ElMessage.success('已触发下线')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.message || '服务下线失败')
  }
}
onMounted(load)
</script>

<style scoped>
.registry-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
</style>
