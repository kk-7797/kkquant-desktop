<template>
  <div class="factor-gov">
    <div class="gov-toolbar">
      <span class="gov-title">因子治理</span>
      <el-button size="small" :loading="pendingLoading" @click="loadPending">刷新待复核</el-button>
      <el-button size="small" :loading="activeLoading" @click="loadActive">刷新 ACTIVE</el-button>
      <span class="gov-hint">draft → 排程运行 → 门槛评估 → 待复核 → 管理员通过 / 驳回</span>
    </div>

    <el-alert
      v-if="govError"
      type="error"
      :closable="false"
      show-icon
      :title="govError"
      class="gov-alert"
    />

    <div class="gov-block">
      <div class="gov-row">
        <span class="gov-step">1. 排程 draft 基准运行</span>
        <el-input-number v-model="enqueueForm.limit" :min="1" :max="50" size="small" aria-label="排程上限" />
        <el-input
          v-model="enqueueForm.universe"
          size="small"
          placeholder="index:000300.SH（默认）"
          aria-label="治理标的池"
          style="width:210px"
        />
        <el-button size="small" :loading="enqueueLoading" @click="runEnqueue">排程运行</el-button>
      </div>
      <p v-if="enqueueResult" class="gov-result">{{ enqueueText }}</p>
    </div>

    <div class="gov-block">
      <div class="gov-row">
        <span class="gov-step">2. 门槛评估</span>
        <el-input-number v-model="evaluateForm.minAbsIc" :step="0.01" :min="0" :max="1" :precision="2" size="small" aria-label="最小绝对 IC" />
        <el-input-number v-model="evaluateForm.maxP" :step="0.01" :min="0" :max="1" :precision="2" size="small" aria-label="最大 p 值" />
        <el-input-number v-model="evaluateForm.minDays" :min="1" :max="2000" size="small" aria-label="最少有效天数" />
        <el-input-number v-model="evaluateForm.maxPerDay" :min="1" :max="50" size="small" aria-label="单日上限" />
        <el-button size="small" :loading="evaluateLoading" @click="runEvaluate">门槛评估</el-button>
      </div>
      <p class="gov-hint">
        判据：|IC| ≥ {{ evaluateForm.minAbsIc }}、p &lt; {{ evaluateForm.maxP }}、有效交易日 ≥ {{ evaluateForm.minDays }}；同族去重不等同因子相关系数去重。
      </p>
      <template v-if="evaluateResult">
        <p class="gov-result">
          扫描 {{ evaluateResult.scanned ?? 0 }} 个 draft，晋级待复核 {{ evaluateResult.promotedCount ?? 0 }} 个。
        </p>
        <el-table
          v-if="evaluateResult.promoted?.length"
          :data="evaluateResult.promoted"
          size="small"
          max-height="200"
          class="gov-table"
        >
          <el-table-column prop="factorCode" label="晋级因子" min-width="160" />
          <el-table-column label="IC 均值" width="100" align="right">
            <template #default="{ row }">{{ fmtMetric(row.icMean) }}</template>
          </el-table-column>
          <el-table-column label="p 值" width="90" align="right">
            <template #default="{ row }">{{ fmtMetric(row.icPValue) }}</template>
          </el-table-column>
          <el-table-column prop="days" label="有效天数" width="90" align="right" />
        </el-table>
        <el-table
          v-if="evaluateResult.notPromoted?.length"
          :data="evaluateResult.notPromoted"
          size="small"
          max-height="200"
          class="gov-table"
        >
          <el-table-column prop="factorCode" label="未晋级因子" min-width="160" />
          <el-table-column prop="reason" label="原因" min-width="220" show-overflow-tooltip />
        </el-table>
      </template>
    </div>

    <div class="gov-block">
      <div class="gov-row">
        <span class="gov-step">3. 待复核（仅 admin / super_admin 可操作）</span>
      </div>
      <el-table
        v-loading="pendingLoading"
        :data="pendingList"
        size="small"
        max-height="240"
        empty-text="暂无待复核因子"
      >
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="factorCode" label="因子编码" min-width="160" />
        <el-table-column prop="factorType" label="类型" width="120" />
        <el-table-column prop="description" label="说明" min-width="220" show-overflow-tooltip />
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button size="small" link type="primary" @click="openReject(row)">驳回</el-button>
            <el-button size="small" link type="success" @click="approve(row)">通过</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div class="gov-block">
      <div class="gov-row">
        <span class="gov-step">4. ACTIVE 因子（与模型特征同屏）</span>
        <el-button size="small" :loading="syncLoading" @click="syncActive">同步 ACTIVE 到引擎</el-button>
        <el-button size="small" :loading="deprecateLoading" @click="deprecateStale">下架长期失效</el-button>
        <span v-if="syncResult" class="gov-result">{{ syncText }}</span>
      </div>
      <p v-if="deprecateResult" class="gov-result">{{ deprecateText }}</p>
      <el-table
        v-loading="activeLoading"
        :data="activeList"
        size="small"
        max-height="260"
        empty-text="暂无 ACTIVE 因子（没有运行记录的也会列出，IC 显示 —）"
      >
        <el-table-column prop="factorCode" label="因子编码" min-width="160" />
        <el-table-column prop="factorType" label="类型" width="130" />
        <el-table-column label="IC 均值" width="100" align="right">
          <template #default="{ row }">{{ fmtMetric(row.icMean) }}</template>
        </el-table-column>
        <el-table-column label="IR" width="90" align="right">
          <template #default="{ row }">{{ fmtMetric(row.ir) }}</template>
        </el-table-column>
        <el-table-column label="p 值" width="90" align="right">
          <template #default="{ row }">{{ fmtMetric(row.icPValue) }}</template>
        </el-table-column>
        <el-table-column prop="days" label="有效天数" width="90" align="right" />
        <el-table-column prop="finishAt" label="最近运行" width="170" />
      </el-table>
    </div>

    <el-dialog v-model="rejectVisible" :title="`驳回因子 — ${rejectTarget?.factorCode || ''}`" width="480px" append-to-body>
      <el-form label-width="80px">
        <el-form-item label="驳回原因" required>
          <el-input
            v-model="rejectReason"
            type="textarea"
            :rows="3"
            placeholder="必填，会写入因子说明"
            aria-label="驳回原因"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="rejectVisible = false">取消</el-button>
        <el-button type="danger" :loading="rejectSubmitting" @click="submitReject">确认驳回</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  approveFactor,
  deprecateStaleFactors,
  enqueueDraftFactorRuns,
  evaluateDraftFactors,
  listActiveFactorStats,
  listPendingFactors,
  rejectFactor,
  syncActiveFactorsToEngine,
  type ActiveFactorStat,
  type DeprecateStaleResult,
  type GovernanceEnqueueResult,
  type GovernanceEvaluateResult,
  type PersistedFactor,
  type SyncActiveResult,
} from '@/api/modules/factor'
import { unwrapApi } from '@/utils/api-response'

const emit = defineEmits<{ (e: 'changed'): void }>()

function errTextOf(e: unknown, fallback: string): string {
  if (e && typeof e === 'object' && 'message' in e && typeof (e as { message: unknown }).message === 'string') {
    return (e as { message: string }).message
  }
  return fallback
}

function fmtMetric(v: unknown): string {
  if (typeof v === 'number' && Number.isFinite(v)) return v.toFixed(4)
  if (typeof v === 'string' && v.trim() && Number.isFinite(Number(v))) return Number(v).toFixed(4)
  return '—'
}

const govError = ref('')

const enqueueForm = ref({ limit: 5, universe: '' })
const enqueueLoading = ref(false)
const enqueueResult = ref<GovernanceEnqueueResult | null>(null)
const enqueueText = computed(() => {
  const r = enqueueResult.value
  if (!r) return ''
  const skipped = r.skipped?.length ? `，跳过 ${r.skipped.length} 个：${r.skipped.join('；')}` : ''
  return `已排程 ${r.queuedCount ?? r.queued?.length ?? 0} 个（区间 ${r.range || '—'}，池 ${r.universe || '—'}）${skipped}`
})

const evaluateForm = ref({ maxPerDay: 5, minAbsIc: 0.03, maxP: 0.05, minDays: 250 })
const evaluateLoading = ref(false)
const evaluateResult = ref<GovernanceEvaluateResult | null>(null)

const pendingLoading = ref(false)
const pendingList = ref<PersistedFactor[]>([])

const activeLoading = ref(false)
const activeList = ref<ActiveFactorStat[]>([])
const syncLoading = ref(false)
const syncResult = ref<SyncActiveResult | null>(null)
const syncText = computed(() => {
  const r = syncResult.value
  if (!r) return ''
  return r.ok ? `已同步 ${r.count ?? 0} 个 ACTIVE 因子到引擎` : `同步未成功：${r.reason || '引擎未接受'}`
})
const deprecateLoading = ref(false)
const deprecateResult = ref<DeprecateStaleResult | null>(null)
const deprecateText = computed(() => {
  const r = deprecateResult.value
  if (!r) return ''
  const codes = (r.deprecated || []).map((d) => d.factorCode).filter(Boolean)
  return `近 ${r.windowDays ?? '—'} 天检查 ${r.scanned ?? 0} 个 ACTIVE，下架 ${r.deprecatedCount ?? codes.length} 个${codes.length ? `：${codes.join('、')}` : ''}`
})

const rejectVisible = ref(false)
const rejectTarget = ref<PersistedFactor | null>(null)
const rejectReason = ref('')
const rejectSubmitting = ref(false)

async function loadPending() {
  pendingLoading.value = true
  govError.value = ''
  try {
    pendingList.value = unwrapApi<PersistedFactor[]>(await listPendingFactors()) || []
  } catch (e: unknown) {
    pendingList.value = []
    govError.value = errTextOf(e, '读取待复核因子失败')
  } finally {
    pendingLoading.value = false
  }
}

async function loadActive() {
  activeLoading.value = true
  govError.value = ''
  try {
    activeList.value = unwrapApi<ActiveFactorStat[]>(await listActiveFactorStats()) || []
  } catch (e: unknown) {
    activeList.value = []
    govError.value = errTextOf(e, '读取 ACTIVE 因子失败')
  } finally {
    activeLoading.value = false
  }
}

async function runEnqueue() {
  enqueueLoading.value = true
  govError.value = ''
  try {
    const universe = enqueueForm.value.universe.trim()
    enqueueResult.value = unwrapApi<GovernanceEnqueueResult>(
      await enqueueDraftFactorRuns({
        limit: enqueueForm.value.limit,
        universe: universe || undefined,
      }),
    )
    ElMessage.success(`排程完成：${enqueueResult.value?.queuedCount ?? 0} 个`)
    await loadPending()
  } catch (e: unknown) {
    ElMessage.error(errTextOf(e, '排程 draft 运行失败'))
  } finally {
    enqueueLoading.value = false
  }
}

async function runEvaluate() {
  evaluateLoading.value = true
  govError.value = ''
  try {
    evaluateResult.value = unwrapApi<GovernanceEvaluateResult>(
      await evaluateDraftFactors({ ...evaluateForm.value }),
    )
    ElMessage.success(`门槛评估完成：晋级 ${evaluateResult.value?.promotedCount ?? 0} 个`)
    await Promise.all([loadPending(), loadActive(), loadLibraryAfterChange()])
  } catch (e: unknown) {
    ElMessage.error(errTextOf(e, '门槛评估失败'))
  } finally {
    evaluateLoading.value = false
  }
}

async function approve(row: PersistedFactor) {
  if (!row.id) return
  try {
    await approveFactor(row.id)
    ElMessage.success(`已通过 ${row.factorCode}`)
    await Promise.all([loadPending(), loadActive(), loadLibraryAfterChange()])
  } catch (e: unknown) {
    ElMessage.error(errTextOf(e, '复核通过失败'))
  }
}

function openReject(row: PersistedFactor) {
  rejectTarget.value = row
  rejectReason.value = ''
  rejectVisible.value = true
}

async function submitReject() {
  if (!rejectTarget.value?.id) return
  const reason = rejectReason.value.trim()
  if (!reason) {
    ElMessage.error('驳回必须填写原因')
    return
  }
  rejectSubmitting.value = true
  try {
    await rejectFactor(rejectTarget.value.id, reason)
    ElMessage.success(`已驳回 ${rejectTarget.value.factorCode}`)
    rejectVisible.value = false
    await Promise.all([loadPending(), loadActive(), loadLibraryAfterChange()])
  } catch (e: unknown) {
    ElMessage.error(errTextOf(e, '复核驳回失败'))
  } finally {
    rejectSubmitting.value = false
  }
}

async function syncActive() {
  syncLoading.value = true
  try {
    syncResult.value = unwrapApi<SyncActiveResult>(await syncActiveFactorsToEngine())
    if (syncResult.value?.ok) ElMessage.success(syncText.value)
    else ElMessage.warning(syncText.value)
  } catch (e: unknown) {
    ElMessage.error(errTextOf(e, '同步 ACTIVE 因子失败'))
  } finally {
    syncLoading.value = false
  }
}

async function deprecateStale() {
  deprecateLoading.value = true
  try {
    deprecateResult.value = unwrapApi<DeprecateStaleResult>(await deprecateStaleFactors())
    ElMessage.success(deprecateText.value)
    await Promise.all([loadPending(), loadActive(), loadLibraryAfterChange()])
  } catch (e: unknown) {
    ElMessage.error(errTextOf(e, '下架长期失效因子失败'))
  } finally {
    deprecateLoading.value = false
  }
}

async function loadLibraryAfterChange() {
  emit('changed')
}

onMounted(() => {
  loadPending()
  loadActive()
})
</script>

<style scoped>
.factor-gov { margin-top: 16px; display: grid; gap: 14px; }
.gov-toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.gov-title { font-weight: 600; }
.gov-hint { font-size: var(--kk-font-size-sm, 12px); color: var(--kk-text-tertiary); }
.gov-alert { margin: 0; }
.gov-block { display: grid; gap: 8px; padding-top: 12px; border-top: 1px solid var(--kk-border-subtle, var(--kk-a-w-080)); }
.gov-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.gov-step { font-weight: 600; font-size: var(--kk-font-size-sm, 12px); }
.gov-result { margin: 0; font-size: var(--kk-font-size-sm, 12px); color: var(--kk-text-secondary); }
.gov-table { margin-top: 4px; }
</style>