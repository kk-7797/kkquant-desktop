<template>
  <div class="sentiment-page">
    <TitleArea title="市场情绪日报" subtitle="市场情绪面概览：涨跌分布、题材热度、板块轮动与龙虎榜" />

    <div class="toolbar">
      <el-date-picker
        v-model="tradeDate"
        type="date"
        value-format="YYYY-MM-DD"
        placeholder="选择交易日"
        style="width: 180px"
        @change="load"
      />
      <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
      <el-button type="primary" :icon="VideoPlay" :loading="running" @click="runReport">生成日报</el-button>
    </div>

    <el-row :gutter="16" class="stat-row" v-loading="loading">
      <el-col :span="4" v-for="s in stats" :key="s.label">
        <el-card shadow="never" class="stat-card">
          <div class="stat-value" :style="{ color: s.color }">{{ s.value }}</div>
          <div class="stat-label">{{ s.label }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16">
      <el-col :span="12">
        <el-card shadow="never" header="题材热度榜">
          <el-table :data="themes" size="small" max-height="320">
            <el-table-column prop="rankNo" label="排名" width="60" />
            <el-table-column prop="theme" label="题材" show-overflow-tooltip />
            <el-table-column prop="stockCount" label="成分数" width="80" align="center" />
          </el-table>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card shadow="never" header="行业板块轮动">
          <el-table :data="industries" size="small" max-height="320">
            <el-table-column prop="rankNo" label="排名" width="60" />
            <el-table-column prop="boardName" label="板块" show-overflow-tooltip />
            <el-table-column prop="chgW" label="涨跌幅%" width="100" align="right">
              <template #default="{ row }">
                <span :style="{ color: (row.chgW ?? 0) >= 0 ? 'var(--el-color-danger)' : 'var(--el-color-success)' }">
                  {{ row.chgW }}
                </span>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="lhb-card" header="龙虎榜">
      <DataTable :data="lhb.list" :loading="loading" stripe @refresh="loadLhb">
        <el-table-column prop="securityCode" label="代码" width="100" />
        <el-table-column prop="securityName" label="名称" width="110" />
        <el-table-column prop="closePrice" label="收盘价" width="100" align="right" />
        <el-table-column prop="changePct" label="涨跌幅%" width="100" align="right" />
        <el-table-column prop="netBuy" label="净买入" width="120" align="right" />
        <el-table-column prop="reason" label="上榜原因" min-width="200" show-overflow-tooltip />
      </DataTable>
      <pagination-bar v-model:current-page="lhb.page" v-model:page-size="lhb.size" :total="lhb.total" @change="loadLhb" />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Refresh, VideoPlay } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  sentimentOverview, sentimentThemes, sentimentIndustries, sentimentLhb, runSentimentReport
} from '@/api/modules/quant-sentiment'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'QuantSentiment' })

const loading = ref(false)
const running = ref(false)
const tradeDate = ref('')

const overview = ref<any>({})
const themes = ref<any[]>([])
const industries = ref<any[]>([])
const lhb = reactive({ list: [] as any[], total: 0, page: 1, size: 10 })

const stats = computed(() => {
  const o = overview.value || {}
  return [
    { label: '上涨', value: o.upCount ?? '—', color: 'var(--el-color-danger)' },
    { label: '下跌', value: o.downCount ?? '—', color: 'var(--el-color-success)' },
    { label: '涨停', value: o.limitUpCnt ?? '—', color: 'var(--el-color-danger)' },
    { label: '跌停', value: o.limitDnCnt ?? '—', color: 'var(--el-color-success)' },
    { label: '龙虎榜', value: o.lhbCount ?? '—', color: 'var(--el-text-color-primary)' },
    { label: '热门题材', value: o.themeCount ?? '—', color: 'var(--el-color-warning)' }
  ]
})

async function load() {
  loading.value = true
  try {
    const params = { tradeDate: tradeDate.value || undefined }
    const [ov, th, ind] = await Promise.all([
      sentimentOverview(params),
      sentimentThemes({ ...params, top: 10 }),
      sentimentIndustries({ ...params, top: 10 })
    ])
    overview.value = (ov as any)?.data?.data || {}
    themes.value = (th as any)?.data?.data || []
    industries.value = (ind as any)?.data?.data || []
    await loadLhb()
  } finally { loading.value = false }
}
async function loadLhb() {
  const res = await sentimentLhb({ tradeDate: tradeDate.value || undefined, page: lhb.page, size: lhb.size })
  const d = (res as any)?.data?.data
  lhb.list = d?.list || []
  lhb.total = d?.total ?? lhb.list.length
}
async function runReport() {
  running.value = true
  try {
    await runSentimentReport({ tradeDate: tradeDate.value || undefined })
    ElMessage.success('日报生成任务已触发')
    await load()
  } catch { ElMessage.error('生成失败') }
  finally { running.value = false }
}

onMounted(load)
</script>

<style scoped>
.sentiment-page { padding: 20px; }
.toolbar { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; }
.stat-row { margin-bottom: 16px; }
.stat-card { text-align: center; }
.stat-value { font-size: var(--kk-font-size-xxl); font-weight: 700; line-height: 1.2; }
.stat-label { font-size: var(--kk-font-size-body); color: var(--el-text-color-secondary); margin-top: 4px; }
.lhb-card { margin-top: 16px; }
</style>
