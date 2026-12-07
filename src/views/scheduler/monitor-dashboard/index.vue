<template>
  <div class="monitor-dashboard-page">
    <TitleArea title="监控面板" subtitle="系统运行监控：Redis 缓存 / JVM·服务器 / 数据库连接池" />

    <div class="actions">
      <el-button :icon="Refresh" :loading="loading" @click="loadAll">刷新</el-button>
    </div>

    <el-row :gutter="16">
      <el-col :span="8">
        <el-card shadow="never" v-loading="cacheLoading" header="Redis 缓存">
          <el-alert v-if="cache.error" type="warning" :closable="false" :title="String(cache.error)" />
          <el-descriptions v-else :column="1" border>
            <el-descriptions-item label="版本">{{ cache.redis_version }}</el-descriptions-item>
            <el-descriptions-item label="内存">{{ cache.used_memory_human }}</el-descriptions-item>
            <el-descriptions-item label="客户端数">{{ cache.connected_clients }}</el-descriptions-item>
            <el-descriptions-item label="Key 数量">{{ cache.dbSize }}</el-descriptions-item>
            <el-descriptions-item label="命令总数">{{ cache.total_commands_processed }}</el-descriptions-item>
            <el-descriptions-item label="命中/未命中">{{ cache.keyspace_hits }} / {{ cache.keyspace_misses }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="never" v-loading="serverLoading" header="服务器 / JVM">
          <el-alert v-if="server.error" type="warning" :closable="false" :title="String(server.error)" />
          <template v-else>
            <div class="metric">
              <span>系统 CPU 负载</span>
              <el-progress :percentage="num(server.cpu?.systemCpuLoad)" />
            </div>
            <div class="metric">
              <span>JVM 堆内存使用</span>
              <el-progress :percentage="num(server.jvm?.heapUsage)" />
            </div>
            <el-descriptions :column="1" border>
              <el-descriptions-item label="CPU 核数">{{ server.cpu?.cpuCount }}</el-descriptions-item>
              <el-descriptions-item label="进程 CPU">{{ server.cpu?.processCpuLoad }}%</el-descriptions-item>
              <el-descriptions-item label="主机名">{{ server.os?.computerName }}</el-descriptions-item>
              <el-descriptions-item label="IP">{{ server.os?.computerIp }}</el-descriptions-item>
              <el-descriptions-item label="JVM 运行时长">{{ server.jvm?.jvmUptime }}</el-descriptions-item>
            </el-descriptions>
          </template>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="never" v-loading="dbLoading" header="数据库连接池">
          <el-alert v-if="db.error" type="warning" :closable="false" :title="String(db.error)" />
          <template v-else>
            <el-descriptions :column="1" border>
              <el-descriptions-item label="类型">{{ db.pool?.dataSourceType }}</el-descriptions-item>
              <el-descriptions-item label="活跃连接">{{ db.pool?.activeCount }}</el-descriptions-item>
              <el-descriptions-item label="空闲连接">{{ db.pool?.idleCount }}</el-descriptions-item>
              <el-descriptions-item label="总连接">{{ db.pool?.totalConnections }} / {{ db.pool?.maximumPoolSize }}</el-descriptions-item>
              <el-descriptions-item label="等待线程">{{ db.pool?.threadsAwaitingConnection }}</el-descriptions-item>
              <el-descriptions-item label="使用率">{{ db.pool?.usageRate }}</el-descriptions-item>
            </el-descriptions>
          </template>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" style="margin-top:16px" v-loading="serverLoading" header="磁盘">
      <el-table :data="server.disk || []" stripe v-if="server.disk?.length">
        <el-table-column prop="diskName" label="盘符" width="100" />
        <el-table-column prop="diskPath" label="类型" width="120" />
        <el-table-column prop="diskTotal" label="总容量" width="140" />
        <el-table-column prop="diskUsed" label="已用" width="140" />
        <el-table-column prop="diskFree" label="可用" width="140" />
        <el-table-column prop="diskUsage" label="使用率" width="120" />
      </el-table>
      <el-empty v-else description="无磁盘信息" />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { getCacheMonitor, getServerMonitor, getDbMonitor } from '@/api/modules/monitor'
import TitleArea from '@/components/business/TitleArea.vue'

defineOptions({ name: 'SchedulerMonitorDashboard' })

const loading = ref(false)
const cacheLoading = ref(false)
const serverLoading = ref(false)
const dbLoading = ref(false)
const cache = reactive<any>({})
const server = reactive<any>({})
const db = reactive<any>({})

function num(v: any) { const n = parseFloat(v); return Number.isFinite(n) ? Math.min(100, n) : 0 }

async function loadAll() {
  loading.value = true
  cacheLoading.value = serverLoading.value = dbLoading.value = true
  try {
    const [c, s, d] = await Promise.all([getCacheMonitor(), getServerMonitor(), getDbMonitor()])
    Object.assign(cache, (c as any)?.data?.data || {})
    Object.assign(server, (s as any)?.data?.data || {})
    Object.assign(db, (d as any)?.data?.data || {})
  } finally { loading.value = false; cacheLoading.value = serverLoading.value = dbLoading.value = false }
}
onMounted(loadAll)
</script>

<style scoped>
.monitor-dashboard-page { padding: 20px; }
.actions { margin-bottom: 12px; }
.metric { display: flex; align-items: center; gap: 12px; margin-bottom: 10px; }
.metric > span { width: 120px; font-size: var(--kk-font-size-body); color: var(--el-text-color-regular); }
</style>
