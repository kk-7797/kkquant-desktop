<template>
  <div class="prosperity-page">
    <TitleArea title="行业景气度" subtitle="行业景气度评分、因子分解与多行业排名" />

    <el-card shadow="never">
      <template #header><span>单行业评分</span></template>
      <div class="row">
        <el-input v-model="industry" placeholder="行业名称，如 半导体" style="width: 240px" @keyup.enter="score" />
        <el-button type="primary" :loading="scoring" @click="score">查询评分</el-button>
      </div>
      <pre class="box" v-if="scoreResult">{{ JSON.stringify(scoreResult, null, 2) }}</pre>
    </el-card>

    <el-card shadow="never" style="margin-top: 16px">
      <template #header><span>多行业排名</span></template>
      <div class="row">
        <el-input v-model="rankInput" type="textarea" :rows="3" placeholder="每行一个行业名称" style="width: 360px" />
        <el-button type="primary" :loading="ranking" @click="rank">计算排名</el-button>
      </div>
      <DataTable v-if="rankList.length" :data="rankList" :loading="ranking" stripe>
        <el-table-column v-for="col in rankCols" :key="col" :prop="col" :label="col" min-width="140" show-overflow-tooltip />
      </DataTable>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { prosperityScore, prosperityRanking } from '@/api/modules/quant-tools'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'

defineOptions({ name: 'QuantProsperity' })

const industry = ref('')
const scoring = ref(false)
const scoreResult = ref<any>(null)
const rankInput = ref('')
const ranking = ref(false)
const rankList = ref<any[]>([])
const rankCols = ref<string[]>([])

async function score() {
  if (!industry.value) { ElMessage.warning('请输入行业名称'); return }
  scoring.value = true
  try { const r = await prosperityScore(industry.value); scoreResult.value = (r as any)?.data?.data } finally { scoring.value = false }
}
async function rank() {
  const industries = rankInput.value.split(/[\s,]+/).map(s => s.trim()).filter(Boolean)
  if (!industries.length) { ElMessage.warning('请输入行业'); return }
  ranking.value = true
  try { const r = await prosperityRanking(industries); rankList.value = (r as any)?.data?.data || []; rankCols.value = rankList.value.length ? Object.keys(rankList.value[0]) : [] } finally { ranking.value = false }
}
onMounted(() => { industry.value = '半导体'; rankInput.value = '半导体\n白酒\n银行' })
</script>

<style scoped>
.prosperity-page { padding: 20px; }
.row { display: flex; gap: 12px; align-items: flex-start; margin-bottom: 12px; flex-wrap: wrap; }
.box { background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); max-height: 320px; overflow: auto; }
</style>
