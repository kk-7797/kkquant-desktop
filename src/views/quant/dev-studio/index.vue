<template>
  <div class="dev-studio-page">
    <TitleArea title="量化开发工作台" subtitle="4 步式研发闭环：基本信息 → 策略自检 → 回测执行 → 历史归档" />

    <el-card shadow="never" v-loading="healthLoading" header="引擎健康检查">
      <el-alert v-if="healthError" type="warning" :closable="false" :title="String(healthError)" />
      <el-descriptions v-else :column="3" border>
        <el-descriptions-item label="状态">
          <el-tag :type="engineHealthy ? 'success' : 'danger'" size="small">{{ engineHealthy ? '健康' : '异常' }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="详情">{{ healthMsg }}</el-descriptions-item>
        <el-descriptions-item label="最近更新">{{ healthLast }}</el-descriptions-item>
      </el-descriptions>
    </el-card>

    <el-card shadow="never" style="margin-top:16px" header="策略源码（自检 / 编译 / 保存）">
      <el-form label-width="90px">
        <el-form-item label="策略ID"><el-input v-model="strategyId" placeholder="可选，存在则更新" style="width:220px" /></el-form-item>
        <el-form-item label="类名"><el-input v-model="className" placeholder="编译用类名" style="width:220px" /></el-form-item>
        <el-form-item label="源码">
          <el-input v-model="source" type="textarea" :rows="8" placeholder="粘贴策略源码（Python）" style="font-family: monospace" />
        </el-form-item>
        <el-form-item>
          <el-button :loading="checking" type="primary" @click="doCheck">策略自检</el-button>
          <el-button :loading="compiling" @click="doCompile">编译</el-button>
          <el-button :loading="saving" @click="doSave">保存策略</el-button>
        </el-form-item>
      </el-form>
      <pre class="result" v-if="resultText">{{ resultText }}</pre>
    </el-card>

    <el-card shadow="never" style="margin-top:16px" header="回测历史">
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
    </el-card>

    <el-dialog v-model="detailVisible" title="回测详情" width="680px">
      <pre class="result">{{ detailText || '无数据' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { devEngineHealth, selfCheckStrategy, compileStrategy, saveStrategy, backtestHistory, backtestDetail } from '@/api/modules/quant-tools'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'

defineOptions({ name: 'QuantDevStudio' })

const healthLoading = ref(false)
const healthError = ref<any>(null)
const engineHealthy = ref(false)
const healthMsg = ref('')
const healthLast = ref('')

const strategyId = ref('')
const className = ref('')
const source = ref('')
const checking = ref(false)
const compiling = ref(false)
const saving = ref(false)
const resultText = ref('')

const histStrategyId = ref('')
const histLoading = ref(false)
const history = ref<any[]>([])
const histCols = ref<string[]>([])
const detailVisible = ref(false)
const detailText = ref('')

function colKeys(rows: any[]) { return rows.length ? Object.keys(rows[0]) : [] }

async function loadHealth() {
  healthLoading.value = true
  try {
    const r = await devEngineHealth()
    const d = (r as any)?.data?.data
    engineHealthy.value = !!(d && (d.connected !== false && d.healthy !== false))
    healthMsg.value = d?.message || (d ? JSON.stringify(d).slice(0, 200) : '无数据')
    healthLast.value = d?.checkedAt || ''
    healthError.value = null
  } catch (e: any) { healthError.value = e?.message || '引擎不可达' } finally { healthLoading.value = false }
}
async function doCheck() {
  if (!source.value) { ElMessage.warning('请输入源码'); return }
  checking.value = true
  try { const r = await selfCheckStrategy(source.value); resultText.value = JSON.stringify((r as any)?.data?.data, null, 2) } catch (e: any) { resultText.value = '自检失败：' + (e?.message || '') } finally { checking.value = false }
}
async function doCompile() {
  if (!source.value || !className.value) { ElMessage.warning('请输入源码与类名'); return }
  compiling.value = true
  try { const r = await compileStrategy(source.value, className.value); resultText.value = JSON.stringify((r as any)?.data?.data, null, 2) } catch (e: any) { resultText.value = '编译失败：' + (e?.message || '') } finally { compiling.value = false }
}
async function doSave() {
  if (!source.value) { ElMessage.warning('请输入源码'); return }
  saving.value = true
  try { const r = await saveStrategy({ strategyId: strategyId.value || undefined, code: strategyId.value, source: source.value }); ElMessage.success('已保存，strategyId=' + ((r as any)?.data?.data ?? '新')); resultText.value = JSON.stringify((r as any)?.data ?? {}, null, 2) } catch (e: any) { ElMessage.error('保存失败：' + (e?.message || '')) } finally { saving.value = false }
}
async function loadHistory() {
  histLoading.value = true
  try { const r = await backtestHistory(histStrategyId.value ? Number(histStrategyId.value) : undefined); history.value = (r as any)?.data?.data?.records || []; histCols.value = colKeys(history.value) } finally { histLoading.value = false }
}
async function viewDetail(row: any) {
  try { const r = await backtestDetail(row.taskId ?? row.id); detailText.value = JSON.stringify((r as any)?.data?.data || row, null, 2) } catch { detailText.value = JSON.stringify(row, null, 2) }
  detailVisible.value = true
}
onMounted(() => { loadHealth(); loadHistory() })
</script>

<style scoped>
.dev-studio-page { padding: 20px; }
.row { display: flex; gap: 12px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
.result { background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); max-height: 320px; overflow: auto; white-space: pre-wrap; }
</style>
