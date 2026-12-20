<template>
  <div class="sentiment-page">
    <PageHeader title="市场情绪日报" description="市场情绪面概览：涨跌分布、题材热度、板块轮动与龙虎榜。">
      <template #actions>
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
      </template>
    </PageHeader>

    <el-row :gutter="16" class="stat-row" v-loading="loading">
      <el-col :span="4" v-for="s in stats" :key="s.label">
        <StatCard :label="s.label" :value="s.value" :status="s.tone" />
      </el-col>
    </el-row>

    <el-row :gutter="16">
      <el-col :span="12">
        <PageCard title="题材热度榜">
          <DataTable :data="themes" :density="themePrefs.density.value" stripe>
            <template #toolbar>
              <TablePrefsControl
                :columns="THEME_COLUMNS"
                :hidden="[...themePrefs.hidden.value]"
                :density="themePrefs.density.value"
                @toggle="themePrefs.toggleHidden"
                @update:density="themePrefs.setDensity"
                @reset="themePrefs.reset"
              />
            </template>
            <el-table-column prop="rankNo" label="排名" width="60" />
            <el-table-column prop="theme" label="题材" show-overflow-tooltip />
            <el-table-column v-if="!themePrefs.isHidden('stockCount')" prop="stockCount" label="成分数" width="80" align="center">
              <template #default="{ row }"><NumberCell :value="row.stockCount" /></template>
            </el-table-column>
          </DataTable>
        </PageCard>
      </el-col>
      <el-col :span="12">
        <PageCard title="行业板块轮动">
          <DataTable :data="industries" :density="industryPrefs.density.value" stripe>
            <template #toolbar>
              <TablePrefsControl
                :columns="INDUSTRY_COLUMNS"
                :hidden="[...industryPrefs.hidden.value]"
                :density="industryPrefs.density.value"
                @toggle="industryPrefs.toggleHidden"
                @update:density="industryPrefs.setDensity"
                @reset="industryPrefs.reset"
              />
            </template>
            <el-table-column prop="rankNo" label="排名" width="60" />
            <el-table-column prop="boardName" label="板块" show-overflow-tooltip />
            <el-table-column v-if="!industryPrefs.isHidden('chgW')" prop="chgW" label="涨跌幅%" width="100" align="right">
              <template #default="{ row }"><NumberCell :value="row.chgW" /></template>
            </el-table-column>
          </DataTable>
        </PageCard>
      </el-col>
    </el-row>

    <PageCard title="龙虎榜" style="margin-top: 16px">
      <StateBlock v-if="lhbError" type="error" :title="`龙虎榜加载失败：${lhbError}`">
          <el-button type="primary" size="small" @click="loadLhb">重试</el-button>
        </StateBlock>
        <template v-else>
        <DataTable :data="lhb.list" :loading="loading" :density="lhbPrefs.density.value" stripe @refresh="loadLhb">
        <template #toolbar>
          <TablePrefsControl
            :columns="LHB_COLUMNS"
            :hidden="[...lhbPrefs.hidden.value]"
            :density="lhbPrefs.density.value"
            @toggle="lhbPrefs.toggleHidden"
            @update:density="lhbPrefs.setDensity"
            @reset="lhbPrefs.reset"
          />
        </template>
        <el-table-column prop="securityCode" label="代码" width="100" />
        <el-table-column prop="securityName" label="名称" width="110" />
        <el-table-column v-if="!lhbPrefs.isHidden('closePrice')" prop="closePrice" label="收盘价" width="100" align="right">
          <template #default="{ row }"><NumberCell :value="row.closePrice" /></template>
        </el-table-column>
        <el-table-column v-if="!lhbPrefs.isHidden('changePct')" prop="changePct" label="涨跌幅%" width="100" align="right">
          <template #default="{ row }"><NumberCell :value="row.changePct" /></template>
        </el-table-column>
        <el-table-column v-if="!lhbPrefs.isHidden('netBuy')" prop="netBuy" label="净买入" width="120" align="right">
          <template #default="{ row }"><PnlText :value="row.netBuy" mode="amount" /></template>
        </el-table-column>
        <el-table-column v-if="!lhbPrefs.isHidden('reason')" prop="reason" label="上榜原因" min-width="200" show-overflow-tooltip />
      </DataTable>
      <PaginationBar v-model:current-page="lhb.page" v-model:page-size="lhb.size" :total="lhb.total" @change="loadLhb" />
        </template>
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Refresh, VideoPlay } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  sentimentOverview,
  sentimentThemes,
  sentimentIndustries,
  sentimentLhb,
  runSentimentReport,
  type SentimentOverview,
  type SentimentTheme,
  type SentimentIndustry,
  type SentimentLhb,
} from '@/api/modules/quant-sentiment'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import StatCard from '@/components/business/StatCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import PnlText from '@/components/business/PnlText.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantSentiment' })

const THEME_COLUMNS = [{ key: 'stockCount', label: '成分数' }]
const INDUSTRY_COLUMNS = [{ key: 'chgW', label: '涨跌幅%' }]
const LHB_COLUMNS = [
  { key: 'closePrice', label: '收盘价' },
  { key: 'changePct', label: '涨跌幅%' },
  { key: 'netBuy', label: '净买入' },
  { key: 'reason', label: '上榜原因' },
]
const themePrefs = useTablePrefs('quant.sentiment.theme')
const industryPrefs = useTablePrefs('quant.sentiment.industry')
const lhbPrefs = useTablePrefs('quant.sentiment.lhb')

type StatTone = 'up' | 'down' | 'neutral' | 'warning'

interface StatItem {
  label: string
  value: number | null
  tone: StatTone
}

const loading = ref(false)
const running = ref(false)
const tradeDate = ref('')

const overview = ref<SentimentOverview>({})
const themes = ref<SentimentTheme[]>([])
const industries = ref<SentimentIndustry[]>([])
const lhbError = ref('')
const lhb = reactive<{ list: SentimentLhb[]; total: number; page: number; size: number }>({
  list: [],
  total: 0,
  page: 1,
  size: 10,
})

const stats = computed<StatItem[]>(() => {
  const o = overview.value
  return [
    { label: '上涨', value: o.upCount ?? null, tone: 'up' },
    { label: '下跌', value: o.downCount ?? null, tone: 'down' },
    { label: '涨停', value: o.limitUpCnt ?? null, tone: 'up' },
    { label: '跌停', value: o.limitDnCnt ?? null, tone: 'down' },
    { label: '龙虎榜', value: o.lhbCount ?? null, tone: 'neutral' },
    { label: '热门题材', value: o.themeCount ?? null, tone: 'warning' },
  ]
})

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  try {
    const params = { tradeDate: tradeDate.value || undefined }
    const [ov, th, ind] = await Promise.all([
      sentimentOverview(params),
      sentimentThemes({ ...params, top: 10 }),
      sentimentIndustries({ ...params, top: 10 }),
    ])
    overview.value = unwrapApi<SentimentOverview>(ov) || {}
    themes.value = unwrapApi<SentimentTheme[]>(th) || []
    industries.value = unwrapApi<SentimentIndustry[]>(ind) || []
    await loadLhb()
  } catch (e) {
    ElMessage.error('情绪数据加载失败：' + errTextOf(e, '未知错误'))
    themes.value = []
    industries.value = []
  } finally {
    loading.value = false
  }
}

async function loadLhb() {
  lhbError.value = ''
  try {
    const res = await sentimentLhb({ tradeDate: tradeDate.value || undefined, page: lhb.page, size: lhb.size })
    const d = unwrapApi<{ list: SentimentLhb[]; total: number }>(res) || { list: [], total: 0 }
    lhb.list = d.list || []
    lhb.total = d.total ?? lhb.list.length
  } catch (e) {
    lhb.list = []
    lhb.total = 0
    lhbError.value = errTextOf(e, '未知错误')
  }
}

async function runReport() {
  running.value = true
  try {
    await runSentimentReport({ tradeDate: tradeDate.value || undefined })
    ElMessage.success('日报生成任务已触发')
    await load()
  } catch (e) {
    ElMessage.error('生成失败：' + errTextOf(e, '未知错误'))
  } finally {
    running.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.sentiment-page { padding: 20px; }
.stat-row { margin-bottom: 16px; }
</style>
