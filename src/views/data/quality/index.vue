<template>
  <div class="data-quality-page">
    <TitleArea title="数据质量" subtitle="质量规则与执行报告（DataQualityController /data/quality/v1）" />

    <el-card shadow="never">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="质量规则" name="rules">
          <div class="filters">
            <el-input v-model="ruleQuery.sourceCode" placeholder="数据源" clearable style="width:160px" @keyup.enter="loadRules" />
            <el-button type="primary" :icon="Search" @click="loadRules">查询</el-button>
            <el-button :icon="Refresh" @click="resetRules">重置</el-button>
            <el-button type="success" :icon="Plus" @click="openRule">新增规则</el-button>
          </div>
          <StateBlock v-if="ruleError" type="error" :title="`质量规则加载失败：${ruleError}`">
            <el-button type="primary" @click="loadRules">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="rules" :loading="ruleLoading" stripe @refresh="loadRules">
            <el-table-column prop="ruleId" label="ID" width="80" />
            <el-table-column prop="ruleCode" label="规则编码" width="140" />
            <el-table-column prop="ruleName" label="规则名称" min-width="160" />
            <el-table-column prop="ruleType" label="类型" width="120" />
            <el-table-column prop="sourceCode" label="数据源" width="130" />
            <el-table-column prop="targetTable" label="目标表" width="140" show-overflow-tooltip />
            <el-table-column prop="enabled" label="启用" width="80">
              <template #default="{ row }"><el-tag :type="row.enabled === 1 ? 'success' : 'info'" size="small">{{ row.enabled === 1 ? '是' : '否' }}</el-tag></template>
            </el-table-column>
            <el-table-column label="操作" width="200" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="openRule(row)">编辑</el-button>
                <el-button link type="success" size="small" @click="checkRule(row)">检查</el-button>
                <el-popconfirm title="确认删除？" @confirm="removeRule(row)">
                  <template #reference><el-button link type="danger" size="small">删除</el-button></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </DataTable>
          <pagination-bar v-model:current-page="ruleQuery.pageNum" v-model:page-size="ruleQuery.pageSize" :total="ruleTotal" @change="loadRules" />
          </template>
        </el-tab-pane>

        <el-tab-pane label="执行报告" name="reports">
          <div class="filters">
            <el-input v-model="reportQuery.ruleId" placeholder="规则ID" clearable style="width:140px" @keyup.enter="loadReports" />
            <el-button type="primary" :icon="Search" @click="loadReports">查询</el-button>
          </div>
          <StateBlock v-if="reportError" type="error" :title="`执行报告加载失败：${reportError}`">
            <el-button type="primary" @click="loadReports">重试</el-button>
          </StateBlock>
          <template v-else>
          <DataTable :data="reports" :loading="reportLoading" stripe @refresh="loadReports">
            <el-table-column prop="reportId" label="ID" width="80" />
            <el-table-column prop="ruleId" label="规则ID" width="90" />
            <el-table-column prop="sourceCode" label="数据源" width="130" />
            <el-table-column prop="executionTime" label="执行时间" width="180" />
            <el-table-column prop="totalCount" label="总数" width="90" />
            <el-table-column prop="passCount" label="通过" width="90" />
            <el-table-column prop="failCount" label="失败" width="90" />
            <el-table-column prop="passRate" label="通过率" width="100">
              <template #default="{ row }"><el-tag :type="row.passRate >= 0.9 ? 'success' : row.passRate >= 0.6 ? 'warning' : 'danger'" size="small">{{ row.passRate != null ? (row.passRate * 100).toFixed(1) + '%' : '-' }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="alertLevel" label="告警级别" width="100">
              <template #default="{ row }"><el-tag size="small">{{ row.alertLevel || '-' }}</el-tag></template>
            </el-table-column>
          </DataTable>
          <pagination-bar v-model:current-page="reportQuery.pageNum" v-model:page-size="reportQuery.pageSize" :total="reportTotal" @change="loadReports" />
          </template>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog v-model="ruleDialog" :title="editing ? '编辑规则' : '新增规则'" width="560px" append-to-body>
      <el-form :model="ruleForm" label-width="100px">
        <el-form-item label="规则编码" required><el-input v-model="ruleForm.ruleCode" /></el-form-item>
        <el-form-item label="规则名称" required><el-input v-model="ruleForm.ruleName" /></el-form-item>
        <el-form-item label="规则类型"><el-select v-model="ruleForm.ruleType" placeholder="请选择规则类型" clearable><el-option v-for="opt in ruleTypeOptions" :key="opt.value" :label="opt.label" :value="opt.value" /></el-select></el-form-item>
        <el-form-item label="数据源"><el-input v-model="ruleForm.sourceCode" /></el-form-item>
        <el-form-item label="目标表"><el-input v-model="ruleForm.targetTable" /></el-form-item>
        <el-form-item label="目标列"><el-input v-model="ruleForm.targetColumn" /></el-form-item>
        <el-form-item label="阈值"><el-input v-model="ruleForm.threshold" placeholder="如 0.9" /></el-form-item>
        <el-form-item label="告警级别"><el-select v-model="ruleForm.alertLevel" placeholder="请选择告警级别" clearable><el-option v-for="opt in alertLevelOptions" :key="opt.value" :label="opt.label" :value="opt.value" /></el-select></el-form-item>
        <el-form-item label="启用"><el-switch v-model="ruleForm.enabled" :active-value="1" :inactive-value="0" /></el-form-item>
        <el-form-item label="配置(JSON)"><el-input v-model="ruleForm.ruleConfigJson" type="textarea" :rows="3" placeholder='{"expr":"..."}' /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="ruleDialog=false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveRule">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  qualityRulePage, qualityReportPage, createQualityRule, updateQualityRule, deleteQualityRule, checkQualityRule
} from '@/api/modules/data'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'DataQualityIndex' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const ruleTypeOptions = [
  { label: '完整性', value: 'COMPLETENESS' },
  { label: '及时性', value: 'TIMELINESS' },
  { label: '一致性', value: 'CONSISTENCY' },
  { label: '唯一性', value: 'UNIQUENESS' },
  { label: '值范围', value: 'VALUE_RANGE' }
]
const alertLevelOptions = [
  { label: '低', value: 'LOW' },
  { label: '中', value: 'MEDIUM' },
  { label: '高', value: 'HIGH' },
  { label: '严重', value: 'CRITICAL' }
]

const activeTab = ref('rules')

const ruleLoading = ref(false)
const ruleError = ref('')
const rules = ref<any[]>([])
const ruleTotal = ref(0)
const ruleQuery = reactive({ pageNum: 1, pageSize: 15, sourceCode: '' })

const reportLoading = ref(false)
const reportError = ref('')
const reports = ref<any[]>([])
const reportTotal = ref(0)
const reportQuery = reactive({ pageNum: 1, pageSize: 15, ruleId: '' })

const ruleDialog = ref(false)
const editing = ref(false)
const saving = ref(false)
const ruleForm = reactive<any>({
  ruleId: undefined, ruleCode: '', ruleName: '', ruleType: '', sourceCode: '', targetTable: '', targetColumn: '',
  threshold: '', alertLevel: '', enabled: 1, ruleConfigJson: ''
})

async function loadRules() {
  ruleLoading.value = true
  ruleError.value = ''
  try {
    const r = await qualityRulePage({ pageNum: ruleQuery.pageNum, pageSize: ruleQuery.pageSize, sourceCode: ruleQuery.sourceCode || undefined })
    const d = (r as any)?.data?.data
    rules.value = d?.records || []
    ruleTotal.value = d?.total ?? rules.value.length
  } catch (e) {
    rules.value = []
    ruleTotal.value = 0
    ruleError.value = errText(e, '质量规则加载失败')
  } finally { ruleLoading.value = false }
}
function resetRules() { ruleQuery.sourceCode = ''; loadRules() }
async function loadReports() {
  reportLoading.value = true
  reportError.value = ''
  try {
    const r = await qualityReportPage({ pageNum: reportQuery.pageNum, pageSize: reportQuery.pageSize, ruleId: reportQuery.ruleId ? Number(reportQuery.ruleId) : undefined })
    const d = (r as any)?.data?.data
    reports.value = d?.records || []
    reportTotal.value = d?.total ?? reports.value.length
  } catch (e) {
    reports.value = []
    reportTotal.value = 0
    reportError.value = errText(e, '执行报告加载失败')
  } finally { reportLoading.value = false }
}
function openRule(row?: any) {
  editing.value = !!row
  Object.assign(ruleForm, row || { ruleId: undefined, ruleCode: '', ruleName: '', ruleType: '', sourceCode: '', targetTable: '', targetColumn: '', threshold: '', alertLevel: '', enabled: 1, ruleConfigJson: '' })
  ruleDialog.value = true
}
async function saveRule() {
  if (!ruleForm.ruleCode || !ruleForm.ruleName) { ElMessage.warning('请填写规则编码与名称'); return }
  saving.value = true
  try {
    if (editing.value && ruleForm.ruleId != null) await updateQualityRule(ruleForm.ruleId, ruleForm)
    else await createQualityRule(ruleForm)
    ElMessage.success('已保存'); ruleDialog.value = false; await loadRules()
  } catch (e) {
    ElMessage.error(errText(e, '保存失败'))
  } finally { saving.value = false }
}
async function checkRule(row: any) {
  try { const r = await checkQualityRule(row.ruleId); ElMessage.success('检查完成，报告ID：' + ((r as any)?.data?.data?.reportId ?? '未知')); loadReports() } catch (e) { ElMessage.error(errText(e, '检查失败')) }
}
async function removeRule(row: any) {
  try { await deleteQualityRule(row.ruleId); ElMessage.success('已删除'); await loadRules() } catch (e) { ElMessage.error(errText(e, '删除失败')) }
}

onMounted(() => { loadRules(); loadReports() })
</script>

<style scoped>
.data-quality-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
