<template>
  <div class="page-container">
    <TitleArea title="实时行情监控" description="行情源连接、快照与入库统计" :loading="loading" show-refresh @refresh="loadAll">
      <template #actions>
        <el-button type="primary" :loading="syncing" @click="sync">触发同步</el-button>
        <el-switch v-model="auto" active-text="自动刷新(15s)" @change="toggleAuto" class="auto" />
      </template>
    </TitleArea>

    <el-card shadow="never" class="section-card">
      <template #header>行情源健康</template>
      <el-row :gutter="16">
        <el-col :span="6" v-for="s in sources" :key="s.source">
          <el-card shadow="hover" class="src-card">
            <div class="src-name">{{ s.source }}</div>
            <el-tag size="small" :type="s.connected === false || s.status === 'DOWN' ? 'danger' : 'success'">
              {{ s.connected === false || s.status === 'DOWN' ? '异常' : '正常' }}
            </el-tag>
            <div class="src-meta">熔断：{{ s.circuitBreaker || '-' }}</div>
            <div class="src-meta">限流：{{ s.rateLimited ?? '-' }}</div>
            <div class="src-meta">检查：{{ formatTime(s.lastCheckTime) }}</div>
          </el-card>
        </el-col>
        <el-col :span="6" v-if="!sources.length">
          <el-empty description="暂无行情源" />
        </el-col>
      </el-row>
    </el-card>

    <el-row :gutter="16" class="mid-row">
      <el-col :span="14">
        <el-card shadow="never" class="section-card">
          <template #header>行情快照</template>
          <el-table :data="snapshot" v-loading="snapLoading" stripe height="320">
            <el-table-column label="标的" prop="symbol" min-width="140" />
            <el-table-column label="最新价" prop="lastPrice" width="120" />
            <el-table-column label="涨跌幅%" width="120">
              <template #default="{ row }">
                <span :style="{ color: Number(row.changePercent) >= 0 ? 'var(--el-color-danger)' : 'var(--el-color-success)' }">
                  {{ row.changePercent ?? '-' }}
                </span>
              </template>
            </el-table-column>
            <el-table-column label="成交量" prop="volume" min-width="140" />
          </el-table>
        </el-card>
      </el-col>
      <el-col :span="10">
        <el-card shadow="never" class="section-card">
          <template #header>入库统计</template>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="已入库">{{ ingest.ingested ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="失败">{{ ingest.failed ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="待入库">{{ ingest.pending ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="同步状态">{{ ingest.syncStatus ?? '-' }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import { formatTime } from '@/utils/relay-ui'
import { getMarketHealth, getMarketSnapshot, getMarketIngestStats, triggerMarketSync } from '@/api/modules/market'

const loading = ref(false)
const snapLoading = ref(false)
const syncing = ref(false)
const auto = ref(false)
const healthRaw = ref<any>(null)
const snapshot = ref<any[]>([])
const ingest = ref<any>({})
let timer: number | undefined

const sources = computed(() => {
  const h = healthRaw.value
  if (!h) return []
  if (Array.isArray(h)) return h
  if (Array.isArray(h?.sources)) return h.sources
  if (h && typeof h === 'object') {
    return Object.entries(h)
      .filter(([, v]) => v && typeof v === 'object')
      .map(([k, v]) => ({ source: (v as any).source || k, ...(v as any) }))
  }
  return []
})

async function loadHealth() {
  try {
    const res: any = await getMarketHealth()
    healthRaw.value = res?.data?.data ?? {}
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '行情健康加载失败')
  }
}

async function loadSnapshot() {
  snapLoading.value = true
  try {
    const res: any = await getMarketSnapshot()
    const body = res?.data?.data ?? res?.data ?? []
    snapshot.value = Array.isArray(body) ? body : (body?.records ?? [])
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '行情快照加载失败')
  } finally {
    snapLoading.value = false
  }
}

async function loadIngest() {
  try {
    const res: any = await getMarketIngestStats()
    ingest.value = res?.data?.data ?? res?.data ?? {}
  } catch {
    /* 入库统计非关键，静默 */
  }
}

async function loadAll() {
  loading.value = true
  await Promise.all([loadHealth(), loadSnapshot(), loadIngest()])
  loading.value = false
}

async function sync() {
  try {
    syncing.value = true
    await triggerMarketSync()
    ElMessage.success('已触发行情同步')
    await loadAll()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '触发同步失败')
  } finally {
    syncing.value = false
  }
}

function toggleAuto(val: boolean | string | number) {
  if (val) timer = window.setInterval(loadAll, 15_000)
  else if (timer) {
    clearInterval(timer)
    timer = undefined
  }
}

onMounted(loadAll)
onUnmounted(() => timer && clearInterval(timer))
</script>

<style scoped lang="scss">
.section-card {
  border-radius: var(--kk-radius-sm);
}
.auto {
  margin-left: 12px;
}
.src-card {
  border-radius: var(--kk-radius-sm);
  text-align: center;
}
.src-name {
  font-weight: 700;
  margin-bottom: 8px;
}
.src-meta {
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
  margin-top: 4px;
}
.mid-row {
  margin-top: 16px;
}
</style>
