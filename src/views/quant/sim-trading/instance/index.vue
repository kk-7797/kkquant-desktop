<template>
  <div class="sim-instance-page">
    <TitleArea title="模拟交易实例" subtitle="管理量化模拟交易实例的生命周期与运行状态" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>实例列表</span>
          <el-button type="primary" size="small" :icon="Plus" @click="openCreate">新建实例</el-button>
        </div>
      </template>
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
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="instanceId" label="实例ID" width="200" show-overflow-tooltip />
        <el-table-column prop="strategyId" label="策略ID" width="100" align="center" />
        <el-table-column prop="initialCapital" label="初始资金" width="130" align="right" />
        <el-table-column prop="status" label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="statusType(row.status)" size="small">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="channel" label="通道" width="110" />
        <el-table-column prop="startedAt" label="启动时间" width="180" />
        <el-table-column label="操作" width="280" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="success" size="small" :disabled="row.status === 'RUNNING'" @click="doAction(row, 'start')">启动</el-button>
            <el-button link type="warning" size="small" :disabled="row.status !== 'RUNNING'" @click="doAction(row, 'pause')">暂停</el-button>
            <el-button link type="primary" size="small" :disabled="row.status !== 'PAUSED'" @click="doAction(row, 'resume')">恢复</el-button>
            <el-button link type="danger" size="small" :disabled="row.status === 'STOPPED'" @click="doAction(row, 'stop')">停止</el-button>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>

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
  listInstances, createInstance, startInstance, pauseInstance, resumeInstance, stopInstance
} from '@/api/modules/quant-sim-trading'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'QuantSimInstance' })

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, status: '', strategyId: undefined as number | undefined })

const dialogVisible = ref(false)
const saving = ref(false)
const formRef = ref<FormInstance>()
const form = reactive({ strategyId: 1, initialCapital: 1000000, slippageMode: 'NONE', slippageValue: 0, riskFreeRate: 0.02 })
const rules: FormRules = {
  strategyId: [{ required: true, message: '请输入策略ID', trigger: 'blur' }],
  initialCapital: [{ required: true, message: '请输入初始资金', trigger: 'blur' }]
}

function statusType(s?: string): 'success' | 'info' | 'warning' | 'danger' | 'primary' {
  return (s === 'RUNNING' ? 'success' : s === 'PAUSED' ? 'warning' : s === 'STOPPED' ? 'info' : 'primary') as any
}
async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await listInstances({ pageNum: query.pageNum, pageSize: query.pageSize, status: query.status || undefined, strategyId: query.strategyId })
    const data = (res as any)?.data?.data
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = (e as Error).message || '未知错误'
  } finally { loading.value = false }
}
function openCreate() {
  Object.assign(form, { strategyId: 1, initialCapital: 1000000, slippageMode: 'NONE', slippageValue: 0, riskFreeRate: 0.02 })
  dialogVisible.value = true
}
async function handleSave() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    saving.value = true
    try {
      await createInstance({ ...form })
      ElMessage.success('实例已创建')
      dialogVisible.value = false
      await load()
    } catch { ElMessage.error('创建失败') }
    finally { saving.value = false }
  })
}
const actions: Record<string, (id: string) => Promise<any>> = {
  start: startInstance, pause: pauseInstance, resume: resumeInstance, stop: stopInstance
}
async function doAction(row: any, act: string) {
  try {
    await actions[act](row.instanceId)
    ElMessage.success('操作成功')
    await load()
  } catch (e) {
    ElMessage.error((e as Error).message || '操作失败，请稍后重试')
  }
}

onMounted(load)
</script>

<style scoped>
.sim-instance-page { padding: 20px; }
.sim-load-error { margin-bottom: 12px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
</style>
