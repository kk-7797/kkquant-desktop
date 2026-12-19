<template>
  <div class="perf-page">
    <TitleArea title="性能监控" subtitle="服务器、数据库与缓存的综合性能概览" />

    <div class="toolbar">
      <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
    </div>

    <StateBlock v-if="loadError" type="error" :title="`性能监控加载失败：${loadError}`">
      <el-button type="primary" @click="load">重试</el-button>
    </StateBlock>

    <template v-else>
    <el-row :gutter="16">
      <el-col :span="8">
        <el-card shadow="never">
          <template #header><span>CPU 使用率</span></template>
          <div class="center"><el-progress type="dashboard" :percentage="toPct(server.cpu?.systemCpuLoad)" :width="150" /></div>
          <div class="center text-muted">{{ server.cpu?.osName || '—' }}</div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never">
          <template #header><span>JVM 堆内存</span></template>
          <div class="center"><el-progress type="dashboard" :percentage="toPct(server.jvm?.heapUsage)" :width="150" :color="jvmColor" /></div>
          <div class="center text-muted">{{ server.jvm?.heapUsed }} / {{ server.jvm?.heapMax }}</div>
        </el-card>
      </el-col>
      <el-col :span="8">
        <el-card shadow="never">
          <template #header><span>数据库连接池</span></template>
          <div class="center"><el-progress type="dashboard" :percentage="toPct(db.pool?.usageRate)" :width="150" :color="dbColor" /></div>
          <div class="center text-muted">{{ db.pool?.activeCount }} / {{ db.pool?.maximumPoolSize }} 活跃 ({{ db.pool?.dataSourceType }})</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16" style="margin-top: 16px">
      <el-col :span="12">
        <el-card shadow="never">
          <template #header><span>磁盘使用率</span></template>
          <div v-for="d in server.disk" :key="d.diskName" class="disk-row">
            <span class="disk-name">{{ d.diskName }} ({{ d.diskPath }})</span>
            <el-progress :percentage="toPct(d.diskUsage)" :color="toPct(d.diskUsage) > 85 ? '#f56c6c' : '#67c23a'" />
            <span class="disk-meta">{{ d.diskUsed }} / {{ d.diskTotal }}</span>
          </div>
          <el-empty v-if="!server.disk?.length" description="无磁盘数据" />
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card shadow="never">
          <template #header>
            <div class="card-head"><span>Redis 缓存</span>
              <el-button link type="danger" size="small" :icon="Delete" @click="clearCache">清空</el-button>
            </div>
          </template>
          <ul class="kv">
            <li><span>版本</span><b>{{ cache.redis_version || '—' }}</b></li>
            <li><span>已用内存</span><b>{{ cache.used_memory_human || '—' }}</b></li>
            <li><span>客户端连接</span><b>{{ cache.connected_clients || '—' }}</b></li>
            <li><span>Key 数量</span><b>{{ cache.dbSize ?? '—' }}</b></li>
            <li><span>命令总数</span><b>{{ cache.total_commands_processed || '—' }}</b></li>
            <li><span>命中 / 未命中</span><b>{{ cache.keyspace_hits || 0 }} / {{ cache.keyspace_misses || 0 }}</b></li>
          </ul>
          <el-alert v-if="cache.error" :title="cache.error" type="warning" :closable="false" />
        </el-card>
      </el-col>
    </el-row>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Refresh, Delete } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { ElMessageBox } from 'element-plus'
import { getServerMonitor, getDbMonitor, getCacheMonitor, clearCache as clearCacheApi } from '@/api/modules/monitor'
import TitleArea from '@/components/business/TitleArea.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'MonitorPerformance' })

const loading = ref(false)
const loadError = ref('')
const server = reactive<any>({ cpu: {}, jvm: {}, disk: [] })
const db = reactive<any>({ pool: {} })
const cache = reactive<any>({})

function toPct(v: any) {
  if (typeof v === 'string' && v.includes('%')) return Math.min(100, Math.max(0, parseFloat(v)))
  const n = parseFloat(v)
  if (isNaN(n)) return 0
  return Math.min(100, Math.max(0, Number(n.toFixed(2))))
}
const jvmColor = '#409eff'
const dbColor = '#e6a23c'

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  const resp = (e as { response?: { data?: { msg?: string } } })?.response?.data
  if (resp?.msg) return resp.msg
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const [s, d, c] = await Promise.all([getServerMonitor(), getDbMonitor(), getCacheMonitor()])
    const sd = (s as any)?.data?.data || {}
    Object.assign(server.cpu, sd.cpu || {})
    Object.assign(server.jvm, sd.jvm || {})
    server.disk = sd.disk || []
    Object.assign(db.pool, (d as any)?.data?.data?.pool || {})
    Object.assign(cache, (c as any)?.data?.data || {})
  } catch (e) {
    loadError.value = errTextOf(e, '未知错误')
  } finally { loading.value = false }
}
async function clearCache() {
  try {
    await ElMessageBox.confirm('确认清空 Redis 当前库？', '提示', { type: 'warning' })
    await clearCacheApi()
    ElMessage.success('清空成功')
    await load()
  } catch { /* cancel */ }
}
onMounted(load)
</script>

<style scoped>
.perf-page { padding: 20px; }
.toolbar { margin-bottom: 16px; }
.center { display: flex; justify-content: center; }
.text-muted { color: var(--el-text-color-secondary); font-size: var(--kk-font-size-body); margin-top: 8px; }
.disk-row { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.disk-name { width: 180px; font-size: var(--kk-font-size-body); }
.disk-meta { width: 160px; font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); text-align: right; }
.kv { list-style: none; padding: 0; margin: 0; }
.kv li { display: flex; justify-content: space-between; padding: 6px 0; font-size: var(--kk-font-size-base); border-bottom: 1px dashed var(--el-border-color-lighter); }
.card-head { display: flex; justify-content: space-between; align-items: center; }
</style>
