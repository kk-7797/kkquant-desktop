<template>
  <div class="risk-rule-page">
    <TitleArea title="风控规则" subtitle="量化交易风控规则配置与预置初始化" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>规则列表</span>
          <div class="head-actions">
            <el-button size="small" :icon="MagicStick" @click="initPreset" :loading="initLoading">预置规则初始化</el-button>
            <el-button type="primary" size="small" :icon="Plus" @click="openCreate">新建规则</el-button>
          </div>
        </div>
      </template>

      <div class="filters">
        <el-select v-model="query.ruleType" placeholder="规则类型" clearable style="width: 160px" @change="load">
          <el-option v-for="t in ruleTypes" :key="t.code" :label="t.name" :value="t.code" />
        </el-select>
        <el-select v-model="query.enabled" placeholder="状态" clearable style="width: 120px" @change="load">
          <el-option label="启用" :value="1" />
          <el-option label="停用" :value="0" />
        </el-select>
      </div>

      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="ruleCode" label="规则编码" width="160" />
        <el-table-column prop="ruleName" label="规则名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="ruleType" label="类型" width="120" />
        <el-table-column prop="layer" label="层级" width="100" />
        <el-table-column prop="scope" label="作用域" width="120" />
        <el-table-column prop="priority" label="优先级" width="90" align="center" />
        <el-table-column label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-switch
              :model-value="row.enabled === 1"
              @change="(v: any) => toggle(row, v)"
            />
          </template>
        </el-table-column>
        <el-table-column label="预置" width="80" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.isPreset === 1" size="small" type="warning">预置</el-tag>
            <span v-else>—</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-popconfirm title="确认删除该规则？" @confirm="remove(row)">
              <template #reference>
                <el-button link type="danger" size="small">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑规则' : '新建规则'" width="620px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="规则编码" prop="ruleCode">
          <el-input v-model="form.ruleCode" :disabled="editing" placeholder="如: MAX_POSITION" />
        </el-form-item>
        <el-form-item label="规则名称" prop="ruleName">
          <el-input v-model="form.ruleName" placeholder="如: 单一标的持仓上限" />
        </el-form-item>
        <el-form-item label="规则类型" prop="ruleType">
          <el-select v-model="form.ruleType" placeholder="选择类型" style="width: 100%">
            <el-option v-for="t in ruleTypes" :key="t.code" :label="t.name" :value="t.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="层级" prop="layer">
          <el-select v-model="form.layer" placeholder="请选择层级" clearable style="width: 100%">
            <el-option v-for="opt in layerOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="作用域" prop="scope">
          <el-select v-model="form.scope" placeholder="请选择作用域" clearable style="width: 100%">
            <el-option v-for="opt in scopeOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="优先级" prop="priority">
          <el-input-number v-model="form.priority" :min="0" :max="999" />
        </el-form-item>
        <el-form-item label="参数(JSON)" prop="params">
          <el-input v-model="form.params" type="textarea" :rows="3" placeholder='{"max": 0.1}' />
        </el-form-item>
        <el-form-item label="描述" prop="description">
          <el-input v-model="form.description" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Plus, MagicStick } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import type { FormInstance, FormRules } from 'element-plus'
import {
  listRiskRules, createRiskRule, updateRiskRule, toggleRiskRule, deleteRiskRule,
  listRuleTypes, initPresetRules, type RiskRuleVO, type RiskRuleTypeVO
} from '@/api/modules/quant-risk-rule'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'

defineOptions({ name: 'QuantRiskRule' })

const layerOptions = [
  { label: 'L1-输入层', value: 'L1' },
  { label: 'L3-规则层', value: 'L3' },
  { label: 'L4-账户层', value: 'L4' },
  { label: 'L5-组合层', value: 'L5' },
  { label: 'L6-通道层', value: 'L6' },
  { label: 'L7-冻结层', value: 'L7' }
]
const scopeOptions = [
  { label: '全局', value: 'GLOBAL' },
  { label: '策略级', value: 'STRATEGY' }
]

const loading = ref(false)
const list = ref<RiskRuleVO[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, ruleType: '', enabled: undefined as number | undefined })
const ruleTypes = ref<RiskRuleTypeVO[]>([])

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const initLoading = ref(false)
const formRef = ref<FormInstance>()
const form = reactive({
  ruleCode: '', ruleName: '', ruleType: '', layer: '', scope: '',
  priority: 50, params: '{}', description: ''
})
const rules: FormRules = {
  ruleCode: [{ required: true, message: '请输入规则编码', trigger: 'blur' }],
  ruleName: [{ required: true, message: '请输入规则名称', trigger: 'blur' }],
  ruleType: [{ required: true, message: '请选择规则类型', trigger: 'change' }],
  priority: [{ required: true, message: '请输入优先级', trigger: 'blur' }]
}

async function load() {
  loading.value = true
  try {
    const res = await listRiskRules({
      pageNum: query.pageNum, pageSize: query.pageSize,
      ruleType: query.ruleType || undefined, enabled: query.enabled
    })
    const data = (res as any)?.data?.data
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
  } finally { loading.value = false }
}
async function loadRuleTypes() {
  try {
    const res = await listRuleTypes()
    ruleTypes.value = (res as any)?.data?.data || []
  } catch { /* ignore */ }
}
async function initPreset() {
  initLoading.value = true
  try {
    const res = await initPresetRules()
    const d = (res as any)?.data?.data
    ElMessage.success(`预置初始化完成：成功 ${d?.successCount ?? 0} / 跳过 ${d?.skippedCount ?? 0} / 失败 ${d?.failedCount ?? 0}`)
    await load()
  } catch { ElMessage.error('预置初始化失败') }
  finally { initLoading.value = false }
}
function openCreate() {
  editing.value = false
  Object.assign(form, { ruleCode: '', ruleName: '', ruleType: '', layer: '', scope: '', priority: 50, params: '{}', description: '' })
  dialogVisible.value = true
}
function openEdit(row: any) {
  editing.value = true
  Object.assign(form, {
    ruleCode: row.ruleCode, ruleName: row.ruleName, ruleType: row.ruleType, layer: row.layer,
    scope: row.scope, priority: row.priority ?? 50, params: row.params || '{}', description: row.description || ''
  })
  dialogVisible.value = true
}
async function handleSave() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    saving.value = true
    try {
      if (editing.value) {
        const code = form.ruleCode
        await updateRiskRule(rowId(code), {
          ruleName: form.ruleName, params: form.params, priority: form.priority,
          description: form.description, enabled: 1
        })
      } else {
        await createRiskRule({
          ruleCode: form.ruleCode, ruleName: form.ruleName, ruleType: form.ruleType,
          layer: form.layer, scope: form.scope, priority: form.priority,
          params: form.params, description: form.description
        })
      }
      ElMessage.success('保存成功')
      dialogVisible.value = false
      await load()
    } catch { ElMessage.error('保存失败') }
    finally { saving.value = false }
  })
}
function rowId(code: string): number {
  const found = list.value.find((r) => r.ruleCode === code)
  return found?.id ?? 0
}
async function toggle(row: any, val: boolean) {
  try {
    await toggleRiskRule(row.id, val ? 1 : 0)
    row.enabled = val ? 1 : 0
    ElMessage.success('状态已更新')
  } catch { /* ignore */ }
}
async function remove(row: any) {
  try {
    await deleteRiskRule(row.id)
    ElMessage.success('已删除')
    await load()
  } catch { /* ignore */ }
}

onMounted(() => { loadRuleTypes(); load() })
</script>

<style scoped>
.risk-rule-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.head-actions { display: flex; gap: 8px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; }
</style>
