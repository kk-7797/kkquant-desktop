<template>
  <div class="sim-instance-page">
    <PageHeader
      title="模拟交易实例"
      description="管理量化模拟交易实例的生命周期与运行状态。"
    >
      <template #actions>
        <el-button type="primary" size="small" :icon="Plus" @click="openCreate">新建实例</el-button>
      </template>
    </PageHeader>

    <PageCard title="实例列表">
      <el-alert
        v-if="loadError"
        class="sim-load-error"
        type="error"
        :closable="false"
        show-icon
        :title="`实例加载失败：${loadError}`"
      >
        <el-button link type="primary" @click="load">重试</el-button>
      </el-alert>
      <DataTable :data="list" :loading="loading" :density="density" stripe @refresh="load">
        <template #toolbar>
          <TablePrefsControl
            :columns="TABLE_COLUMNS"
            :hidden="[...hidden]"
            :density="density"
            @toggle="toggleHidden"
            @update:density="setDensity"
            @reset="handleResetPrefs"
          />
        </template>
        <el-table-column prop="instanceId" label="实例ID" width="200" show-overflow-tooltip />
        <el-table-column v-if="!isHidden('strategyId')" prop="strategyId" label="策略ID" width="100" align="center" />
        <el-table-column v-if="!isHidden('initialCapital')" prop="initialCapital" label="初始资金" width="130" align="right">
          <template #default="{ row }"><NumberCell :value="row.initialCapital" /></template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100" align="center">
          <template #default="{ row }">
            <StatusTag :status="row.status" :map="INSTANCE_STATUS_MAP" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('channel')" prop="channel" label="通道" width="110" />
        <el-table-column v-if="!isHidden('startedAt')" prop="startedAt" label="启动时间" width="180" />
        <el-table-column label="操作" width="280" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="success" size="small" :disabled="row.status === 'RUNNING'" @click="doAction(row, 'start')">启动</el-button>
            <el-button link type="warning" size="small" :disabled="row.status !== 'RUNNING'" @click="doAction(row, 'pause')">暂停</el-button>
            <el-button link type="primary" size="small" :disabled="row.status !== 'PAUSED'" @click="doAction(row, 'resume')">恢复</el-button>
            <el-button link type="danger" size="small" :disabled="row.status === 'STOPPED'" @click="doAction(row, 'stop')">停止</el-button>
          </template>
        </el-table-column>
      </DataTable>
      <PaginationBar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </PageCard>

    <el-dialog v-model="dialogVisible" title="新建模拟实例" width="520px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="策略ID" prop="strategyId">
          <el-input-number v-model="form.strategyId" :min="1" style="width: 100%" />
        </el-form-item>
        <el-form-item label="初始资金" prop="initialCapital">
          <el-input-number v-model="form.initialCapital" :min="0" :step="10000" style="width: 100%" />
        </el-form-item>
        <el-form-item label="滑点模式">
          <el-select v-model="form.slippageMode" style="width: 100%">
            <el-option label="无滑点" value="NONE" />
            <el-option label="固定" value="FIXED" />
            <el-option label="比例" value="RATIO" />
          </el-select>
        </el-form-item>
        <el-form-item label="滑点值">
          <el-input-number v-model="form.slippageValue" :min="0" style="width: 100%" />
        </el-form-item>
        <el-form-item label="无风险利率">
          <el-input-number v-model="form.riskFreeRate" :min="0" :max="1" :step="0.01" style="width: 100%" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import type { FormInstance, FormRules } from 'element-plus'
import {
  listInstances, createInstance, startInstance, pauseInstance, resumeInstance, stopInstance,
  type SimInstanceVO,
} from '@/api/modules/quant-sim-trading'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantSimInstance' })

const INSTANCE_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  RUNNING: { text: '运行中', tone: 'ok' },
  PAUSED: { text: '已暂停', tone: 'warn' },
  STOPPED: { text: '已停止', tone: 'muted' },
  INIT: { text: '启动中', tone: 'warn' },
  ERROR: { text: '异常', tone: 'error' },
}

const loading = ref(false)
const loadError = ref('')
const list = ref<SimInstanceVO[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, status: '', strategyId: undefined as number | undefined })

const TABLE_COLUMNS = [
  { key: 'strategyId', label: '策略ID' },
  { key: 'initialCapital', label: '初始资金' },
  { key: 'channel', label: '通道' },
  { key: 'startedAt', label: '启动时间' },
]
const { density, hidden, isHidden, toggleHidden, setDensity, reset: resetTablePrefs } = useTablePrefs('quant.sim-instance')

const dialogVisible = ref(false)
const saving = ref(false)
const formRef = ref<FormInstance>()
const form = reactive({ strategyId: undefined as number | undefined, initialCapital: 1000000, slippageMode: 'NONE', slippageValue: 0, riskFreeRate: 0.02 })
const rules: FormRules = {
  strategyId: [{ required: true, message: '请输入策略ID', trigger: 'blur' }],
  initialCapital: [{ required: true, message: '请输入初始资金', trigger: 'blur' }]
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await listInstances({ pageNum: query.pageNum, pageSize: query.pageSize, status: query.status || undefined, strategyId: query.strategyId })
    const data = unwrapApi<{ records?: SimInstanceVO[]; list?: SimInstanceVO[]; total?: number }>(res)
    list.value = data.records ?? data.list ?? []
    total.value = data.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = e instanceof Error ? e.message || '未知错误' : '未知错误'
  } finally { loading.value = false }
}
function openCreate() {
  Object.assign(form, { strategyId: undefined, initialCapital: 1000000, slippageMode: 'NONE', slippageValue: 0, riskFreeRate: 0.02 })
  dialogVisible.value = true
}
async function handleSave() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid || form.strategyId == null) return
    saving.value = true
    try {
      await createInstance({
        strategyId: Number(form.strategyId),
        initialCapital: form.initialCapital,
        slippageMode: form.slippageMode,
        slippageValue: form.slippageValue,
        riskFreeRate: form.riskFreeRate,
      })
      ElMessage.success('实例已创建')
      dialogVisible.value = false
      await load()
    } catch { ElMessage.error('创建失败') }
    finally { saving.value = false }
  })
}
const actions: Record<string, (id: string) => Promise<unknown>> = {
  start: startInstance, pause: pauseInstance, resume: resumeInstance, stop: stopInstance
}
async function doAction(row: unknown, act: string) {
  const id = (row as Partial<SimInstanceVO>).instanceId
  if (!id) return
  try {
    await actions[act](id)
    ElMessage.success('操作成功')
    await load()
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message || '操作失败，请稍后重试' : '操作失败，请稍后重试')
  }
}

function handleResetPrefs() {
  resetTablePrefs()
  load()
}

onMounted(load)
</script>

<style scoped>
.sim-instance-page { padding: 20px; }
.sim-load-error { margin-bottom: 12px; }
</style>
