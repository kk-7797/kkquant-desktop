<template>
  <div class="dev-studio-page">
    <PageHeader
      title="量化开发工作台"
      description="4 步式研发闭环：基本信息 → 策略自检 → 回测执行 → 历史归档"
    />

    <PageCard title="引擎健康检查" v-loading="healthLoading">
      <el-alert v-if="healthError" type="warning" :closable="false" :title="healthError" />
      <el-descriptions v-else :column="3" border>
        <el-descriptions-item label="状态">
          <el-tag :type="engineHealthy ? 'success' : 'danger'" size="small">{{ engineHealthy ? '健康' : '异常' }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="详情">{{ healthMsg }}</el-descriptions-item>
        <el-descriptions-item label="最近更新">{{ healthLast }}</el-descriptions-item>
      </el-descriptions>
    </PageCard>

    <PageCard title="策略源码（自检 / 编译 / 保存）" class="studio-card">
      <el-form label-width="90px">
        <el-form-item label="策略ID">
          <el-input v-model="strategyId" placeholder="可选，存在则更新" style="width:220px" />
        </el-form-item>
        <el-form-item label="类名">
          <el-input v-model="className" placeholder="编译用类名" style="width:220px" />
        </el-form-item>
        <el-form-item label="源码">
          <el-input v-model="source" type="textarea" :rows="8" placeholder="粘贴策略源码（Python）" style="font-family: monospace" />
        </el-form-item>
        <el-form-item>
          <el-button :loading="checking" type="primary" @click="doCheck">策略自检</el-button>
          <el-button :loading="compiling" @click="doCompile">编译</el-button>
          <el-button :loading="saving" @click="doSave">保存策略</el-button>
        </el-form-item>
      </el-form>
      <el-alert v-if="resultError" type="warning" :closable="false" :title="resultError" />
      <ResultFields v-else :data="resultData" empty-text="暂无自检 / 编译 / 保存结果" />
    </PageCard>

    <PageCard title="回测历史" class="studio-card">
      <div class="row">
        <el-input v-model="histStrategyId" placeholder="策略ID(可选)" style="width:180px" />
        <el-button :icon="Refresh" @click="loadHistory">查询</el-button>
      </div>
      <DataTable :data="history" :loading="histLoading" stripe @refresh="loadHistory">
        <el-table-column v-for="col in histCols" :key="col" :prop="col" :label="col" min-width="130" show-overflow-tooltip />
        <el-table-column label="操作" width="90" align="center" fixed="right">
          <template #default="{ row }"><el-button link type="primary" size="small" @click="viewDetail(row)">详情</el-button></template>
        </el-table-column>
      </DataTable>
    </PageCard>

    <el-dialog v-model="detailVisible" title="回测详情" width="680px">
      <ResultFields :data="detailData" empty-text="暂无回测详情" />
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { devEngineHealth, selfCheckStrategy, compileStrategy, saveStrategy, backtestHistory, backtestDetail } from '@/api/modules/quant-tools'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import ResultFields from '@/components/business/ResultFields.vue'

defineOptions({ name: 'QuantDevStudio' })

interface HistoryRow {
  taskId?: number
  id?: number
  strategyId?: number
  status?: string
  [key: string]: unknown
}
type ResultData = Record<string, unknown> | null

const healthLoading = ref(false)
const healthError = ref('')
const engineHealthy = ref(false)
const healthMsg = ref('')
const healthLast = ref('')

const strategyId = ref('')
const className = ref('')
const source = ref('')
const checking = ref(false)
const compiling = ref(false)
const saving = ref(false)
const resultData = ref<ResultData>(null)
const resultError = ref('')

const histStrategyId = ref('')
const histLoading = ref(false)
const history = ref<HistoryRow[]>([])
const histCols = ref<string[]>([])
const detailVisible = ref(false)
const detailData = ref<ResultData>(null)

function colKeys(rows: HistoryRow[]) { return rows.length ? Object.keys(rows[0]) : [] }

/** 捕获异常 → 安全文案；非 Error 走兜底，不取 any。 */
function errTextOf(e: unknown, fallback: string): string {
  if (e && typeof e === 'object' && 'message' in e && typeof (e as { message: unknown }).message === 'string') {
    return (e as { message: string }).message
  }
  return fallback
}

async function loadHealth() {
  healthLoading.value = true
  try {
    const r = await devEngineHealth()
    const d = (r as { data?: { data?: Record<string, unknown> } })?.data?.data
    engineHealthy.value = !!(d && (d.connected !== false && d.healthy !== false))
    healthMsg.value = typeof d?.message === 'string' ? d.message : d ? JSON.stringify(d).slice(0, 200) : '无数据'
    healthLast.value = typeof d?.checkedAt === 'string' ? d.checkedAt : ''
    healthError.value = ''
  } catch (e: unknown) {
    healthError.value = errTextOf(e, '引擎不可达')
  } finally {
    healthLoading.value = false
  }
}

async function doCheck() {
  if (!source.value) { ElMessage.warning('请输入源码'); return }
  checking.value = true
  resultError.value = ''
  try {
    const r = await selfCheckStrategy(source.value)
    resultData.value = (r as { data?: { data?: ResultData } })?.data?.data ?? null
  } catch (e: unknown) {
    resultError.value = '自检失败：' + errTextOf(e, '')
    resultData.value = null
  } finally {
    checking.value = false
  }
}

async function doCompile() {
  if (!source.value || !className.value) { ElMessage.warning('请输入源码与类名'); return }
  compiling.value = true
  resultError.value = ''
  try {
    const r = await compileStrategy(source.value, className.value)
    resultData.value = (r as { data?: { data?: ResultData } })?.data?.data ?? null
  } catch (e: unknown) {
    resultError.value = '编译失败：' + errTextOf(e, '')
    resultData.value = null
  } finally {
    compiling.value = false
  }
}

async function doSave() {
  if (!source.value) { ElMessage.warning('请输入源码'); return }
  saving.value = true
  try {
    const r = await saveStrategy({ strategyId: strategyId.value || undefined, code: strategyId.value, source: source.value })
    const savedId = (r as { data?: { data?: unknown } })?.data?.data
    ElMessage.success('已保存，strategyId=' + (savedId ?? '新'))
    resultData.value = ((r as { data?: unknown })?.data ?? {}) as Record<string, unknown>
  } catch (e: unknown) {
    ElMessage.error('保存失败：' + errTextOf(e, ''))
  } finally {
    saving.value = false
  }
}

async function loadHistory() {
  histLoading.value = true
  try {
    const r = await backtestHistory(histStrategyId.value ? Number(histStrategyId.value) : undefined)
    history.value = (r as { data?: { data?: { records?: HistoryRow[] } } })?.data?.data?.records || []
    histCols.value = colKeys(history.value)
  } catch {
    history.value = []
    histCols.value = []
  } finally {
    histLoading.value = false
  }
}

async function viewDetail(row: HistoryRow) {
  const taskId = row.taskId ?? row.id
  if (taskId == null) {
    detailData.value = row as Record<string, unknown>
    detailVisible.value = true
    return
  }
  try {
    const r = await backtestDetail(taskId)
    detailData.value = (r as { data?: { data?: ResultData } })?.data?.data ?? row as Record<string, unknown>
  } catch {
    detailData.value = row as Record<string, unknown>
  }
  detailVisible.value = true
}

onMounted(() => { loadHealth(); loadHistory() })
</script>

<style scoped>
.dev-studio-page { padding: 20px; display: flex; flex-direction: column; gap: 16px; }
.studio-card { margin-top: 0; }
.row { display: flex; gap: 12px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
</style>
