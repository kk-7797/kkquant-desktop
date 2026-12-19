<template>
  <div class="page-container">
    <TitleArea title="行情数据中心" description="行情数据源注册与健康中心" :loading="loading" show-refresh @refresh="loadAll">
      <template #actions>
        <el-button type="primary" :loading="syncing" @click="sync">全量同步</el-button>
        <el-switch v-model="auto" active-text="自动刷新(20s)" @change="toggleAuto" class="auto" />
      </template>
    </TitleArea>

    <StateBlock v-if="healthError" type="error" :title="`行情数据中心加载失败：${healthError}`">
      <el-button type="primary" @click="loadAll">重试</el-button>
    </StateBlock>

    <template v-else>
    <el-row :gutter="16" class="src-row">
      <el-col :span="8" v-for="s in sources" :key="s.source">
        <el-card shadow="hover" class="src-card" :class="cardClass(s)">
          <div class="src-head">
            <span class="src-name">{{ s.source }}</span>
            <el-tag size="small" :type="ok(s) ? 'success' : 'danger'">{{ ok(s) ? '健康' : '异常' }}</el-tag>
          </div>
          <el-descriptions :column="1" size="small" class="src-desc">
            <el-descriptions-item label="熔断">{{ s.circuitBreaker || '-' }}</el-descriptions-item>
            <el-descriptions-item label="限流">{{ s.rateLimited ?? '-' }}</el-descriptions-item>
            <el-descriptions-item label="最后检查">{{ formatTime(s.lastCheckTime) }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </el-col>
      <el-col :span="8" v-if="!sources.length">
        <el-empty description="未检测到行情数据源" />
      </el-col>
    </el-row>

    <el-card shadow="never" class="section-card">
      <template #header>
        <div class="snap-header">
          <span>近期快照</span>
          <div class="snap-query">
            <el-input
              v-model="snapSymbols"
              size="small"
              placeholder="标的代码，逗号分隔，如 SH600519,SZ000858"
              style="width: 280px"
              aria-label="快照标的"
              @keyup.enter="loadSnapshot"
            />
            <el-button size="small" :loading="snapLoading" @click="loadSnapshot">查询</el-button>
          </div>
        </div>
      </template>
      <el-table :data="snapshot" v-loading="snapLoading" stripe height="300" empty-text="输入标的代码查询实时快照">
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
        <el-table-column label="成交量" width="130" align="right">
          <template #default="{ row }">{{ row.volume ?? '-' }}</template>
        </el-table-column>
        <el-table-column label="成交额" width="130" align="right">
          <template #default="{ row }">{{ row.amount ?? '-' }}</template>
        </el-table-column>
        <el-table-column label="换手率%" width="100" align="right">
          <template #default="{ row }">{{ row.turnoverRate ?? '-' }}</template>
        </el-table-column>
        <el-table-column label="时间" width="160">
          <template #default="{ row }">{{ formatTime(row.ts) }}</template>
        </el-table-column>
        <el-table-column label="来源" prop="source" width="100" />
      </el-table>
    </el-card>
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

function ok(s: any) {
  return s.connected !== false && s.status !== 'DOWN'
}
function cardClass(s: any) {
  return ok(s) ? 'card-ok' : 'card-bad'
}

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
async function loadAll() {
  loading.value = true
  await Promise.all([loadHealth(), loadSnapshot()])
  loading.value = false
}
async function sync() {
  try {
    syncing.value = true
    await triggerMarketSync()
    ElMessage.success('已触发全量同步')
    await loadAll()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.msg || e?.message || '同步失败')
  } finally {
    syncing.value = false
  }
}
function toggleAuto(val: boolean | string | number) {
  if (val) timer = window.setInterval(loadAll, 20_000)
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
  margin-top: 16px;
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
  border-left: 4px solid var(--el-color-success);
}
.card-bad {
  border-left-color: var(--el-color-danger);
}
.src-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}
.src-name {
  font-weight: 700;
}
.src-desc {
  margin-top: 4px;
}
</style>
