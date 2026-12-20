<template>
  <div class="page-container">
    <TitleArea title="实时行情监控" description="行情源连接、快照与入库统计" :loading="loading" show-refresh @refresh="loadAll">
      <template #actions>
        <el-button type="primary" :loading="syncing" @click="sync">触发同步</el-button>
        <el-switch v-model="auto" active-text="自动刷新(15s)" @change="toggleAuto" class="auto" />
      </template>
    </TitleArea>

    <StateBlock v-if="healthError" type="error" :title="`实时行情监控加载失败：${healthError}`">
      <el-button type="primary" @click="loadAll">重试</el-button>
    </StateBlock>

    <template v-else>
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
          <template #header>
            <div class="snap-header">
              <span>行情快照</span>
              <div class="snap-query">
                <el-input
                  v-model="snapSymbols"
                  size="small"
                  placeholder="如 SH600519,SZ000858"
                  style="width: 220px"
                  aria-label="快照标的"
                  @keyup.enter="loadSnapshot"
                />
                <el-button size="small" :loading="snapLoading" @click="loadSnapshot">查询</el-button>
              </div>
            </div>
          </template>
          <el-table :data="snapshot" v-loading="snapLoading" stripe height="320" empty-text="输入标的代码查询实时快照">
            <el-table-column label="代码" prop="symbol" min-width="110" />
            <el-table-column label="名称" prop="name" min-width="100" />
            <el-table-column label="最新价" width="100" align="right">
              <template #default="{ row }">{{ row.latestPrice ?? '-' }}</template>
            </el-table-column>
            <el-table-column label="昨收" width="100" align="right">
              <template #default="{ row }">{{ row.prevClose ?? '-' }}</template>
            </el-table-column>
            <el-table-column label="涨跌额" width="100" align="right">
              <template #default="{ row }">{{ row.change ?? '-' }}</template>
            </el-table-column>
            <el-table-column label="涨跌幅%" width="110" align="right">
              <template #default="{ row }">
                <span :style="{ color: Number(row.pctChg) >= 0 ? 'var(--el-color-danger)' : 'var(--el-color-success)' }">
                  {{ row.pctChg ?? '-' }}
                </span>
              </template>
            </el-table-column>
            <el-table-column label="成交量" width="120" align="right">
              <template #default="{ row }">{{ row.volume ?? '-' }}</template>
            </el-table-column>
            <el-table-column label="成交额" width="120" align="right">
              <template #default="{ row }">{{ row.amount ?? '-' }}</template>
            </el-table-column>
            <el-table-column label="换手率%" width="95" align="right">
              <template #default="{ row }">{{ row.turnoverRate ?? '-' }}</template>
            </el-table-column>
            <el-table-column label="时间" width="150">
              <template #default="{ row }">{{ formatTime(row.ts) }}</template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
      <el-col :span="10">
        <el-card shadow="never" class="section-card">
          <template #header>入库统计</template>
          <el-alert v-if="ingestError" type="warning" :closable="false" show-icon :title="`入库统计读取失败：${ingestError}`">
            <el-button size="small" plain @click="loadIngest">重试</el-button>
          </el-alert>
          <el-descriptions v-else :column="1" border>
            <el-descriptions-item label="已入库">{{ ingest.ingested ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="失败">{{ ingest.failed ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="待入库">{{ ingest.pending ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="同步状态">{{ ingest.syncStatus ?? '-' }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
    </el-row>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { formatTime } from '@/utils/relay-ui'
import {
  extractMarketSnapshotList,
  getMarketHealth,
  getMarketSnapshot,
  getMarketIngestStats,
  triggerMarketSync,
  type MarketSnapshotItem,
} from '@/api/modules/market'

const loading = ref(false)
const snapLoading = ref(false)
const syncing = ref(false)
const auto = ref(false)
const healthRaw = ref<any>(null)
const healthError = ref('')
const snapshot = ref<MarketSnapshotItem[]>([])
const snapSymbols = ref('SH600519,SZ000858')
const ingest = ref<any>({})
const ingestError = ref('')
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
    healthError.value = ''
  } catch (e: any) {
    healthRaw.value = null
    healthError.value = e?.response?.data?.msg || e?.message || '行情健康加载失败'
  }
}

async function loadSnapshot() {
  const symbols = snapSymbols.value.trim()
  if (!symbols) {
    snapshot.value = []
    return
  }
  snapLoading.value = true
  try {
    const res = await getMarketSnapshot(symbols)
    snapshot.value = extractMarketSnapshotList(res)
  } catch (e: any) {
    snapshot.value = []
    ElMessage.error(e?.response?.data?.msg || e?.message || '行情快照加载失败')
  } finally {
    snapLoading.value = false
  }
}

async function loadIngest() {
  ingestError.value = ''
  try {
    const res: any = await getMarketIngestStats()
    ingest.value = res?.data?.data ?? res?.data ?? {}
  } catch (e: any) {
    ingest.value = {}
    ingestError.value = e?.response?.data?.msg || e?.message || '请求失败'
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
.snap-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.snap-query {
  display: flex;
  align-items: center;
  gap: 8px;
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
