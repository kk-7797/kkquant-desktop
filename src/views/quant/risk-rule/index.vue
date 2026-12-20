<template>
  <div class="risk-rule-page">
    <PageHeader
      title="风控规则"
      description="量化交易风控规则配置与预置初始化；预置规则由系统初始化，不建议删除。"
    >
      <template #actions>
        <el-button size="small" :icon="MagicStick" @click="initPreset" :loading="initLoading">预置规则初始化</el-button>
        <el-button type="primary" size="small" :icon="Plus" @click="openCreate">新建规则</el-button>
      </template>
    </PageHeader>

    <PageCard title="规则列表">
      <div class="filters">
        <el-select v-model="query.ruleType" placeholder="规则类型" clearable style="width: 160px" @change="load">
          <el-option v-for="t in ruleTypes" :key="t.code" :label="t.name" :value="t.code" />
        </el-select>
        <el-select v-model="query.enabled" placeholder="状态" clearable style="width: 120px" @change="load">
          <el-option label="启用" :value="1" />
          <el-option label="停用" :value="0" />
        </el-select>
        <span v-if="ruleTypesError" class="type-error">
          规则类型读取失败：{{ ruleTypesError }}
          <el-button link type="primary" size="small" @click="loadRuleTypes">重试</el-button>
        </span>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`风控规则读取失败：${loadError}`">
        <el-button type="primary" size="small" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="ruleCode" label="规则编码" width="160" />
        <el-table-column prop="ruleName" label="规则名称" min-width="180" show-overflow-tooltip />
        <el-table-column label="类型" width="120">
          <template #default="{ row }">{{ typeLabel(row.ruleType) }}</template>
        </el-table-column>
        <el-table-column label="层级" width="110">
          <template #default="{ row }">{{ layerLabel(row.layer) }}</template>
        </el-table-column>
        <el-table-column label="作用域" width="140">
          <template #default="{ row }">
            {{ scopeLabel(row.scope) }}
            <span v-if="row.scope === 'STRATEGY' && row.strategyId != null" class="scope-strategy">#{{ row.strategyId }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="priority" label="优先级" width="90" align="center" />
        <el-table-column label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-switch
              :model-value="row.enabled === 1"
              @change="(v) => toggle(row, v)"
            />
          </template>
        </el-table-column>
        <el-table-column label="预置" width="80" align="center">
          <template #default="{ row }">
            <StatusTag v-if="row.isPreset === 1" status="preset" :map="PRESET_MAP" />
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
      <PaginationBar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </PageCard>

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
  listRuleTypes, initPresetRules, type RiskRuleVO, type RiskRuleTypeVO, type RiskRuleInitResultVO
} from '@/api/modules/quant-risk-rule'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantRiskRule' })

const LAYER_MAP: Record<string, string> = {
  L1: 'L1-输入层', L3: 'L3-规则层', L4: 'L4-账户层',
  L5: 'L5-组合层', L6: 'L6-通道层', L7: 'L7-冻结层',
}
const SCOPE_MAP: Record<string, string> = { GLOBAL: '全局', STRATEGY: '策略级' }
const PRESET_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  preset: { text: '预置', tone: 'warn' },
}

function typeLabel(code?: string): string {
  const hit = ruleTypes.value.find((t) => t.code === code)
  return hit?.name || code || '—'
}
function layerLabel(v?: string): string { return v ? LAYER_MAP[v] ?? v : '—' }
function scopeLabel(v?: string): string { return v ? SCOPE_MAP[v] ?? v : '—' }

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
const loadError = ref('')
const ruleTypesError = ref('')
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
  loadError.value = ''
  try {
    const res = await listRiskRules({
      pageNum: query.pageNum, pageSize: query.pageSize,
      ruleType: query.ruleType || undefined, enabled: query.enabled
    })
    const data = unwrapApi<{ records?: RiskRuleVO[]; list?: RiskRuleVO[]; total?: number }>(res)
    list.value = data.records ?? data.list ?? []
    total.value = data.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = (e as Error)?.message || '接口异常'
  } finally { loading.value = false }
}
async function loadRuleTypes() {
  ruleTypesError.value = ''
  try {
    const res = await listRuleTypes()
    ruleTypes.value = unwrapApi<RiskRuleTypeVO[]>(res) || []
  } catch (e) {
    ruleTypes.value = []
    ruleTypesError.value = (e as Error)?.message || '接口异常'
  }
}
async function initPreset() {
  initLoading.value = true
  try {
    const res = await initPresetRules()
    const d = unwrapApi<RiskRuleInitResultVO>(res)
    ElMessage.success(`预置初始化完成：成功 ${d?.successCount ?? 0} / 跳过 ${d?.skippedCount ?? 0} / 失败 ${d?.failedCount ?? 0}`)
    await load()
  } catch (e) { ElMessage.error(`预置初始化失败：${(e as Error)?.message || '接口异常'}`) }
  finally { initLoading.value = false }
}
function openCreate() {
  editing.value = false
  Object.assign(form, { ruleCode: '', ruleName: '', ruleType: '', layer: '', scope: '', priority: 50, params: '{}', description: '' })
  dialogVisible.value = true
}
function openEdit(row: RiskRuleVO) {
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
    } catch (e) { ElMessage.error(`保存失败：${(e as Error)?.message || '接口异常'}`) }
    finally { saving.value = false }
  })
}
function rowId(code: string): number {
  const found = list.value.find((r) => r.ruleCode === code)
  return found?.id ?? 0
}
async function toggle(row: RiskRuleVO, val: boolean | string | number) {
  if (row.id == null) return
  const on = val === true || val === 1 || val === '1'
  try {
    await toggleRiskRule(row.id, on ? 1 : 0)
    row.enabled = on ? 1 : 0
    ElMessage.success('状态已更新')
  } catch (e) {
    row.enabled = on ? 0 : 1
    ElMessage.error(`状态更新失败：${(e as Error)?.message || '接口异常'}`)
  }
}
async function remove(row: RiskRuleVO) {
  if (row.id == null) return
  try {
    await deleteRiskRule(row.id)
    ElMessage.success('已删除')
    await load()
  } catch (e) {
    ElMessage.error(`删除失败：${(e as Error)?.message || '接口异常'}`)
  }
}

onMounted(() => { loadRuleTypes(); load() })
</script>

<style scoped>
.risk-rule-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; align-items: center; flex-wrap: wrap; }
.type-error { font-size: var(--el-font-size-extra-small); color: var(--el-color-warning); }
.scope-strategy { margin-left: 6px; color: var(--el-text-color-secondary); font-size: var(--kk-font-size-sm); }
</style>
