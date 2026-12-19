<template>
  <div class="report-template-page">
    <PageHeader title="研报模板" description="研究报告模板的新建、编辑与启停；停用模板不可用于新建研报，存量研报按原模板 ID 渲染。">
      <template #actions>
        <el-button type="primary" size="small" :icon="Plus" @click="openCreate">新建模板</el-button>
      </template>
    </PageHeader>

    <PageCard>
      <FilterBar :model="{ typeFilter }">
        <el-form-item label="报告类型">
          <el-select v-model="typeFilter" placeholder="全部类型" clearable style="width: 160px" @change="load">
            <el-option v-for="(label, value) in REPORT_TYPE_LABELS" :key="value" :label="label" :value="value" />
          </el-select>
        </el-form-item>
      </FilterBar>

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
        <el-table-column prop="templateId" label="ID" width="90" />
        <el-table-column prop="templateName" label="模板名称" min-width="200" show-overflow-tooltip />
        <el-table-column v-if="!isHidden('reportType')" label="报告类型" width="130" align="center">
          <template #default="{ row }">
            <el-tag size="small">{{ REPORT_TYPE_LABELS[row.reportType as string] || row.reportType || '—' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('description')" prop="description" label="说明" min-width="220" show-overflow-tooltip />
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <StatusTag :status="row.status" :map="TEMPLATE_STATUS_MAP" />
          </template>
        </el-table-column>
        <el-table-column v-if="!isHidden('updateTime')" label="更新时间" width="170">
          <template #default="{ row }">{{ row.updateTime || row.createTime || '—' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="200" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-popconfirm
              :title="row.status === 'ENABLED' ? '确认停用该模板？停用后不能再用于新建研报' : '确认启用该模板？'"
              @confirm="toggle(row)"
            >
              <template #reference>
                <el-button link :type="row.status === 'ENABLED' ? 'warning' : 'success'" size="small">
                  {{ row.status === 'ENABLED' ? '停用' : '启用' }}
                </el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
    </PageCard>

    <el-dialog v-model="dialogVisible" :title="form.templateId ? '编辑研报模板' : '新建研报模板'" width="640px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="96px">
        <el-form-item label="模板名称" prop="templateName">
          <el-input v-model="form.templateName" placeholder="如: 周度策略复盘模板" maxlength="120" />
        </el-form-item>
        <el-form-item label="报告类型" prop="reportType">
          <el-select v-model="form.reportType" placeholder="请选择报告类型" style="width: 100%">
            <el-option v-for="(label, value) in REPORT_TYPE_LABELS" :key="value" :label="label" :value="value" />
          </el-select>
        </el-form-item>
        <el-form-item label="说明" prop="description">
          <el-input v-model="form.description" placeholder="模板适用场景说明" maxlength="300" />
        </el-form-item>
        <el-form-item label="章节定义" prop="chaptersJson">
          <el-input
            v-model="form.chaptersJson"
            type="textarea"
            :rows="8"
            placeholder='可选，JSON 格式，如: [{"title":"核心观点","required":true}]'
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" :title="current?.templateName || '模板详情'" size="520px">
      <div v-loading="detailLoading">
        <template v-if="current">
          <div class="detail-meta">
            <StatusTag :status="current.status" :map="TEMPLATE_STATUS_MAP" />
            <el-tag size="small">{{ REPORT_TYPE_LABELS[current.reportType as string] || current.reportType || '—' }}</el-tag>
          </div>
          <p class="detail-desc">{{ current.description || '暂无说明' }}</p>
          <pre class="detail-body">{{ prettyChapters(current.chaptersJson) }}</pre>
        </template>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import type { FormInstance, FormRules } from 'element-plus'
import {
  listReportTemplates,
  getReportTemplate,
  saveReportTemplate,
  toggleReportTemplate,
  type ReportTemplate,
} from '@/api/modules/quant-report'
import PageHeader from '@/components/business/PageHeader.vue'
import FilterBar from '@/components/business/FilterBar.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantReportTemplate' })

const REPORT_TYPE_LABELS: Record<string, string> = {
  INDUSTRY_DEEP: '行业深度',
  INDUSTRY: '行业',
  THEME: '主题',
  STRATEGY: '策略',
}

const TEMPLATE_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  ENABLED: { text: '已启用', tone: 'ok' },
  DISABLED: { text: '已停用', tone: 'muted' },
}

const loading = ref(false)
const list = ref<ReportTemplate[]>([])
const typeFilter = ref('')

const TABLE_COLUMNS = [
  { key: 'reportType', label: '报告类型' },
  { key: 'description', label: '说明' },
  { key: 'updateTime', label: '更新时间' },
]
const { density, hidden, isHidden, toggleHidden, setDensity, saveFilter, filter, reset: resetTablePrefs } = useTablePrefs('quant.report-template')

onMounted(() => {
  if (typeof filter.value.reportType === 'string') typeFilter.value = filter.value.reportType
  load()
})

const dialogVisible = ref(false)
const saving = ref(false)
const formRef = ref<FormInstance>()
const form = reactive<Partial<ReportTemplate>>({
  templateId: undefined,
  templateName: '',
  reportType: '',
  description: '',
  chaptersJson: '',
})

const rules: FormRules = {
  templateName: [{ required: true, message: '请输入模板名称', trigger: 'blur' }],
  reportType: [{ required: true, message: '请选择报告类型', trigger: 'change' }],
  chaptersJson: [
    {
      validator: (_rule, value, callback) => {
        const text = String(value ?? '').trim()
        if (!text) return callback()
        try {
          JSON.parse(text)
          callback()
        } catch {
          callback(new Error('章节定义需为合法 JSON'))
        }
      },
      trigger: 'blur',
    },
  ],
}

const detailVisible = ref(false)
const detailLoading = ref(false)
const current = ref<ReportTemplate | null>(null)

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

function prettyChapters(text?: string): string {
  const raw = (text ?? '').trim()
  if (!raw) return '（未定义章节，使用默认骨架）'
  try {
    return JSON.stringify(JSON.parse(raw), null, 2)
  } catch {
    return raw
  }
}

async function load() {
  saveFilter({ reportType: typeFilter.value })
  loading.value = true
  try {
    const res = await listReportTemplates({ reportType: typeFilter.value || undefined, includeDisabled: true })
    list.value = unwrapApi<ReportTemplate[]>(res) ?? []
  } catch (e) {
    list.value = []
    ElMessage.error('模板列表加载失败：' + errTextOf(e, '未知错误'))
  } finally {
    loading.value = false
  }
}

function openCreate() {
  form.templateId = undefined
  form.templateName = ''
  form.reportType = ''
  form.description = ''
  form.chaptersJson = ''
  dialogVisible.value = true
}

function openEdit(row: unknown) {
  const r = row as ReportTemplate
  form.templateId = r.templateId
  form.templateName = r.templateName ?? ''
  form.reportType = r.reportType ?? ''
  form.description = r.description ?? ''
  form.chaptersJson = r.chaptersJson ?? ''
  dialogVisible.value = true
}

async function handleSave() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    saving.value = true
    try {
      await saveReportTemplate({
        templateId: form.templateId,
        templateName: form.templateName,
        reportType: form.reportType,
        description: form.description,
        chaptersJson: form.chaptersJson?.trim() || undefined,
        // 编辑时不改状态，避免把已停用模板保存后意外启用；新建由后端默认 ENABLED
        ...(form.templateId == null ? { status: 'ENABLED' } : {}),
      })
      ElMessage.success(form.templateId ? '模板已更新' : '模板创建成功')
      dialogVisible.value = false
      await load()
    } catch (e) {
      ElMessage.error('保存失败：' + errTextOf(e, '未知错误'))
    } finally {
      saving.value = false
    }
  })
}

async function openDetail(row: unknown) {
  const r = row as ReportTemplate
  if (r.templateId == null) return
  current.value = r
  detailVisible.value = true
  detailLoading.value = true
  try {
    const res = await getReportTemplate(r.templateId)
    current.value = unwrapApi<ReportTemplate>(res) ?? r
  } catch (e) {
    ElMessage.error('模板详情加载失败：' + errTextOf(e, '未知错误'))
  } finally {
    detailLoading.value = false
  }
}

async function toggle(row: unknown) {
  const r = row as ReportTemplate
  if (r.templateId == null) return
  const next = r.status === 'ENABLED' ? 'DISABLED' : 'ENABLED'
  try {
    await toggleReportTemplate(r.templateId, next)
    ElMessage.success(next === 'ENABLED' ? '模板已启用' : '模板已停用')
    await load()
  } catch (e) {
    ElMessage.error('状态切换失败：' + errTextOf(e, '未知错误'))
  }
}

function handleResetPrefs() {
  resetTablePrefs()
  typeFilter.value = ''
  load()
}
</script>

<style scoped>
.report-template-page { padding: 20px; }
.detail-meta { display: flex; align-items: center; gap: 12px; margin-bottom: 12px; }
.detail-desc { margin: 0 0 12px; font-size: var(--kk-font-size-body); color: var(--el-text-color-secondary); }
.detail-body {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: var(--kk-font-size-body);
  line-height: 1.7;
  color: var(--el-text-color-primary);
  background: var(--el-fill-color-light);
  padding: 12px;
  border-radius: var(--kk-radius-sm);
  margin: 0;
}
</style>