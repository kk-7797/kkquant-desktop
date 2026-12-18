<template>
  <div class="prosperity-page">
    <PageHeader title="行业景气度" description="行业景气度评分、因子分解与多行业排名。" />

    <PageCard title="单行业评分">
      <div class="row">
        <el-input v-model="industry" placeholder="行业名称，如 半导体" style="width: 240px" @keyup.enter="score" />
        <el-button type="primary" :loading="scoring" @click="score">查询评分</el-button>
      </div>
      <ResultFields :data="scoreResult" empty-text="暂无评分结果" />
    </PageCard>

    <PageCard title="多行业排名" style="margin-top: 16px">
      <div class="row">
        <el-input v-model="rankInput" type="textarea" :rows="3" placeholder="每行一个行业名称" style="width: 360px" />
        <el-button type="primary" :loading="ranking" @click="rank">计算排名</el-button>
      </div>
      <DataTable v-if="rankList.length" :data="rankList" :loading="ranking" stripe>
        <el-table-column v-for="col in rankCols" :key="col" :prop="col" :label="col" min-width="140" show-overflow-tooltip />
      </DataTable>
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { prosperityScore, prosperityRanking } from '@/api/modules/quant-tools'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import ResultFields from '@/components/business/ResultFields.vue'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantProsperity' })

type RankRow = Record<string, unknown>

const industry = ref('')
const scoring = ref(false)
const scoreResult = ref<Record<string, unknown> | null>(null)
const rankInput = ref('')
const ranking = ref(false)
const rankList = ref<RankRow[]>([])
const rankCols = ref<string[]>([])

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

async function score() {
  if (!industry.value) {
    ElMessage.warning('请输入行业名称')
    return
  }
  scoring.value = true
  try {
    const r = await prosperityScore(industry.value)
    scoreResult.value = unwrapApi<Record<string, unknown>>(r)
  } catch (e) {
    scoreResult.value = null
    ElMessage.error('评分查询失败：' + errTextOf(e, '未知错误'))
  } finally {
    scoring.value = false
  }
}

async function rank() {
  const industries = rankInput.value.split(/[\s,]+/).map((s) => s.trim()).filter(Boolean)
  if (!industries.length) {
    ElMessage.warning('请输入行业')
    return
  }
  ranking.value = true
  try {
    const r = await prosperityRanking(industries)
    rankList.value = unwrapApi<RankRow[]>(r) || []
    rankCols.value = rankList.value.length ? Object.keys(rankList.value[0]) : []
  } catch (e) {
    rankList.value = []
    rankCols.value = []
    ElMessage.error('排名计算失败：' + errTextOf(e, '未知错误'))
  } finally {
    ranking.value = false
  }
}

onMounted(() => {
  industry.value = '半导体'
  rankInput.value = '半导体\n白酒\n银行'
})
</script>

<style scoped>
.prosperity-page { padding: 20px; }
.row { display: flex; gap: 12px; align-items: flex-start; margin-bottom: 12px; flex-wrap: wrap; }
</style>
