<template>
  <div class="page-container">
    <TitleArea title="数据中心监控" description="Nacos 注册中心服务实例状态" :loading="loading" show-refresh @refresh="load" />

    <el-card shadow="never" class="section-card">
      <el-table :data="list" v-loading="loading" stripe>
        <el-table-column label="服务ID" prop="id" min-width="200" show-overflow-tooltip />
        <el-table-column label="服务名" prop="name" min-width="200" show-overflow-tooltip />
        <el-table-column label="实例数" prop="instances" width="110" />
        <el-table-column label="健康状态" width="130">
          <template #default="{ row }">
            <el-tag size="small" :type="healthType(row.healthStatus)">{{ row.healthStatus || '-' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="运行时长" prop="uptime" min-width="160" show-overflow-tooltip />
        <el-table-column label="操作" width="120" fixed="right">
          <template #default="{ row }">
            <el-button link type="danger" :disabled="row.healthStatus !== 'UP'" @click="offline(row)">下线</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无注册服务" />
        </template>
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import { listServices, offlineService } from '@/api/modules/monitor'

const loading = ref(false)
const list = ref<any[]>([])

function healthType(s?: string) {
  if (s === 'UP') return 'success'
  if (s === 'DOWN') return 'danger'
  return 'info'
}

async function load() {
  loading.value = true
  try {
    const res: any = await listServices()
    const body = res?.data?.data ?? res?.data ?? []
    list.value = Array.isArray(body) ? body : (body?.records ?? [])
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '服务列表加载失败')
  } finally {
    loading.value = false
  }
}

async function offline(row: any) {
  try {
    await ElMessageBox.confirm(`确认下线服务 ${row.name}？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    await offlineService(row.id)
    ElMessage.success('已下线')
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '下线失败')
  }
}

onMounted(load)
</script>

<style scoped lang="scss">
.section-card {
  border-radius: var(--kk-radius-sm);
}
</style>
