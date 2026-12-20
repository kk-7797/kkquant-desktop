<script setup lang="ts">
/**
 * P2b 文件导入：CSV/Parquet → 列映射 → 校验 → 预览 → 落本地仓。
 *
 * 只负责「财务/板块/涨停池/证券目录/除权除息」这类 FQGate 没有的事实数据；
 * 除权除息事件导入后，可在设置页生成复权因子（adj.factor）。
 * 导入成功不代表策略已经能用（运行时投递在 P3），所以文案不写「能力已点亮」。
 */
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { invoke, isTauri } from '@/composables/useTauri'
import {
  deleteDataImportDataset,
  getDataImportDatasets,
  getDataImportSpecs,
  importDataFile,
  previewDataImport,
  type DataImportCapability,
  type DataImportDataset,
  type DataImportPreview
} from '@/api/modules/data-capability'

const props = defineProps<{ open: boolean; initialCapability?: string }>()
const emit = defineEmits<{
  (e: 'update:open', value: boolean): void
  (e: 'imported'): void
}>()

const visible = computed({
  get: () => props.open,
  set: (value: boolean) => emit('update:open', value)
})

const capabilities = ref<DataImportCapability[]>([])
const capability = ref('fundamental.report')
const filePath = ref('')
const datasetName = ref('')
const preview = ref<DataImportPreview | null>(null)
const mapping = ref<Record<string, string>>({})
const mappingDirty = ref(false)
const loadingSpecs = ref(false)
const previewing = ref(false)
const importing = ref(false)
const errorText = ref('')
const datasets = ref<DataImportDataset[]>([])
const datasetsError = ref('')

const currentSpec = computed(
  () => capabilities.value.find((c) => c.capability === capability.value) || null
)

const mappingFields = computed(() => {
  const spec = preview.value || currentSpec.value
  if (!spec) return []
  return [
    ...spec.required.map((f) => ({ ...f, required: true })),
    ...spec.optional.map((f) => ({ ...f, required: false }))
  ]
})

const sampleColumns = computed(() => {
  const rows = preview.value?.sample ?? []
  const keys: string[] = []
  for (const row of rows) {
    for (const key of Object.keys(row)) {
      if (!keys.includes(key)) keys.push(key)
    }
  }
  return keys.slice(0, 10)
})

const canImport = computed(() => {
  return !!preview.value?.ok && !mappingDirty.value && !importing.value
})

function datasetRange(row: DataImportDataset): string {
  if (!row.startDate && !row.endDate) return '无日期（静态）'
  return `${row.startDate || '—'} ~ ${row.endDate || '—'}`
}

function cellText(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

async function loadSpecs() {
  loadingSpecs.value = true
  errorText.value = ''
  datasetsError.value = ''
  try {
    const [specRes, datasetRes] = await Promise.allSettled([
      getDataImportSpecs(),
      getDataImportDatasets()
    ])
    if (specRes.status === 'fulfilled') {
      capabilities.value = specRes.value.capabilities
      if (!capabilities.value.some((c) => c.capability === capability.value)) {
        capability.value = capabilities.value[0]?.capability || ''
      }
    } else {
      capabilities.value = []
      errorText.value = (specRes.reason as Error)?.message || '读取导入配置失败'
    }
    if (datasetRes.status === 'fulfilled') {
      datasets.value = datasetRes.value.datasets
    } else {
      datasets.value = []
      datasetsError.value = (datasetRes.reason as Error)?.message || '读取失败'
    }
  } finally {
    loadingSpecs.value = false
  }
}

async function refreshDatasets() {
  datasetsError.value = ''
  try {
    datasets.value = (await getDataImportDatasets()).datasets
  } catch (e) {
    datasetsError.value = (e as Error)?.message || '读取失败'
  }
}

function resetPreview() {
  preview.value = null
  mapping.value = {}
  mappingDirty.value = false
  errorText.value = ''
}

function chooseFile() {
  if (!isTauri()) {
    ElMessage.info('网页端请直接填本机文件绝对路径；桌面端可用「选择文件」')
    return
  }
  void invoke<string | null>('open_dialog', {
    mode: 'open',
    filters: [['CSV / Parquet', 'csv', 'txt', 'parquet']]
  }).then((path) => {
    if (path) {
      filePath.value = path
      resetPreview()
    }
  }).catch((e) => {
    ElMessage.error(`打开文件选择器失败：${(e as Error)?.message || e}`)
  })
}

async function runPreview() {
  if (!filePath.value.trim()) {
    ElMessage.warning('先选择或填写文件路径')
    return
  }
  previewing.value = true
  errorText.value = ''
  try {
    const res = await previewDataImport(
      filePath.value.trim(),
      capability.value,
      mappingDirty.value ? mapping.value : undefined
    )
    preview.value = res.preview
    mapping.value = { ...res.preview.mapping }
    mappingDirty.value = false
    if (!res.preview.ok) {
      errorText.value = res.preview.errors[0]?.message || '文件校验未通过'
    }
  } catch (e) {
    errorText.value = (e as Error)?.message || '预览失败'
    preview.value = null
  } finally {
    previewing.value = false
  }
}

function updateMapping(field: string, source: string) {
  if (source) mapping.value = { ...mapping.value, [field]: source }
  else {
    const next = { ...mapping.value }
    delete next[field]
    mapping.value = next
  }
  mappingDirty.value = true
}

async function confirmImport() {
  if (!preview.value?.ok || mappingDirty.value) return
  importing.value = true
  try {
    const res = await importDataFile(
      filePath.value.trim(),
      capability.value,
      datasetName.value.trim(),
      mapping.value
    )
    ElMessage.success(
      `已导入 ${res.dataset.rowCount} 行、${res.dataset.symbolCount} 个标的`
    )
    resetPreview()
    filePath.value = ''
    datasetName.value = ''
    await refreshDatasets()
    emit('imported')
  } catch (e) {
    errorText.value = (e as Error)?.message || '导入失败'
  } finally {
    importing.value = false
  }
}

async function removeDataset(row: DataImportDataset) {
  try {
    await ElMessageBox.confirm(
      `删除「${row.name}」的 ${row.rowCount} 行导入数据？原文件副本一并清理。`,
      '删除导入数据集',
      { confirmButtonText: '删除', cancelButtonText: '取消', type: 'warning' }
    )
  } catch {
    return
  }
  try {
    await deleteDataImportDataset(row.id)
    ElMessage.success('已删除')
    await refreshDatasets()
    emit('imported')
  } catch (e) {
    ElMessage.error(`删除失败：${(e as Error)?.message || '接口异常'}`)
  }
}

watch(
  () => props.open,
  (open) => {
    if (open) {
      // 从能力行点「导入」进来时直接落到对应数据类型，省一次查找
      if (props.initialCapability) capability.value = props.initialCapability
      resetPreview()
      void loadSpecs()
    }
  }
)

watch(capability, () => {
  resetPreview()
})
</script>

<template>
  <el-dialog v-model="visible" title="导入文件数据" width="780px" append-to-body>
    <div class="di-body">
      <div class="di-hint">
        支持 CSV（.csv/.txt）与 Parquet，单文件上限 200MB / 20 万行。文件会复制到本地仓
        imports 目录，源文件移动后仍可复现；导入只代表数据已入库，策略运行时投递在 P3 接入。
        「除权除息」导入后，可在设置页数据能力里生成复权因子。
      </div>

      <div class="di-form">
        <label class="di-label">数据类型</label>
        <el-select v-model="capability" :loading="loadingSpecs" class="di-cap" placeholder="选择类型">
          <el-option
            v-for="item in capabilities"
            :key="item.capability"
            :label="item.label"
            :value="item.capability"
          />
        </el-select>
        <label class="di-label">文件</label>
        <div class="di-file">
          <el-input v-model="filePath" placeholder="C:\Users\...\fundamental.csv" clearable />
          <el-button plain @click="chooseFile">选择文件</el-button>
          <el-button type="primary" plain :loading="previewing" @click="runPreview">
            预览
          </el-button>
        </div>
        <label class="di-label">数据集名</label>
        <el-input v-model="datasetName" placeholder="留空用文件名" maxlength="60" />
      </div>

      <el-alert
        v-if="errorText"
        :title="errorText"
        type="error"
        :closable="false"
        show-icon
        class="di-alert"
      />

      <template v-if="preview">
        <div class="di-stats">
          <div class="di-stat"><b>{{ preview.rowCount }}</b><span>总行数</span></div>
          <div class="di-stat"><b>{{ preview.validRows }}</b><span>有效行</span></div>
          <div class="di-stat"><b>{{ preview.invalidRows }}</b><span>无效行</span></div>
          <div class="di-stat"><b>{{ preview.symbolCount }}</b><span>标的数</span></div>
          <div class="di-stat di-stat--wide">
            <b>{{ preview.startDate || '—' }} ~ {{ preview.endDate || '—' }}</b><span>日期范围</span>
          </div>
        </div>

        <div v-if="preview.errors.length" class="di-issues">
          <div v-for="(item, idx) in preview.errors" :key="`${item.row}-${item.field}-${idx}`" class="di-issue">
            <span class="di-issue-row">{{ item.row > 0 ? `第 ${item.row} 行` : '文件' }}</span>
            <span>{{ item.message }}</span>
          </div>
        </div>
        <div v-if="preview.warnings.length" class="di-warnings">
          <div v-for="(item, idx) in preview.warnings" :key="idx">· {{ item }}</div>
        </div>

        <div class="di-section-title">
          列映射
          <span v-if="mappingDirty" class="di-dirty">映射已修改，需重新预览生效</span>
        </div>
        <div class="di-map-grid">
          <div v-for="field in mappingFields" :key="field.field" class="di-map-row">
            <span class="di-map-name">
              {{ field.label }}
              <em v-if="field.required">必填</em>
            </span>
            <el-select
              :model-value="mapping[field.field] || ''"
              placeholder="不映射"
              clearable
              filterable
              class="di-map-select"
              @update:model-value="(v: string) => updateMapping(field.field, v)"
            >
              <el-option v-for="col in preview.columns" :key="col" :label="col" :value="col" />
            </el-select>
          </div>
        </div>

        <div v-if="preview.sample.length" class="di-section-title">数据预览（前 5 行）</div>
        <el-table v-if="preview.sample.length" :data="preview.sample" size="small" border class="di-table">
          <el-table-column
            v-for="col in sampleColumns"
            :key="col"
            :label="mappingFields.find((f) => f.field === col)?.label || col"
            min-width="110"
            show-overflow-tooltip
          >
            <template #default="{ row }">{{ cellText(row[col]) }}</template>
          </el-table-column>
        </el-table>
      </template>

      <div class="di-section-title di-datasets-title">已导入数据集</div>
      <el-alert
        v-if="datasetsError"
        :title="`数据集列表刷新失败：${datasetsError}`"
        type="warning"
        :closable="false"
        show-icon
        class="di-alert"
      >
        <el-button size="small" plain @click="refreshDatasets">重试</el-button>
      </el-alert>
      <div v-else-if="!datasets.length" class="di-empty">还没有导入任何文件。</div>
      <div v-for="row in datasets" :key="row.id" class="di-dataset">
        <div class="di-dataset-main">
          <div class="di-dataset-name">{{ row.name }}</div>
          <div class="di-dataset-meta">
            {{ row.capability }} · {{ row.rowCount }} 行 · {{ row.symbolCount }} 个标的 ·
            {{ datasetRange(row) }} · {{ row.format.toUpperCase() }}
            <span v-if="row.error" class="di-dataset-warn">（{{ row.error }}）</span>
          </div>
        </div>
        <el-button link type="danger" @click="removeDataset(row)">删除</el-button>
      </div>
    </div>

    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
      <el-tooltip
        :disabled="!mappingDirty"
        content="映射改过，先点「预览」重新校验"
        placement="top"
      >
        <span>
          <el-button type="primary" :disabled="!canImport" :loading="importing" @click="confirmImport">
            确认导入
          </el-button>
        </span>
      </el-tooltip>
    </template>
  </el-dialog>
</template>

<style scoped>
.di-body { max-height: 68vh; overflow-y: auto; padding-right: 4px; }
.di-hint { font-size: var(--kk-font-size-sm); line-height: 1.7; color: var(--el-text-color-secondary); margin-bottom: 14px; }
.di-form { display: grid; grid-template-columns: 72px 1fr; gap: 10px 12px; align-items: center; }
.di-label { font-size: var(--kk-font-size-body); color: var(--el-text-color-regular); }
.di-cap { width: 240px; }
.di-file { display: flex; gap: 8px; }
.di-alert { margin-top: 12px; }
.di-stats { display: flex; flex-wrap: wrap; gap: 10px; margin: 14px 0 10px; }
.di-stat {
  min-width: 92px; padding: 8px 12px; border-radius: var(--kk-radius-control);
  background: var(--el-fill-color-light); display: flex; flex-direction: column; gap: 2px;
}
.di-stat b { font-size: var(--kk-font-size-lg); }
.di-stat span { font-size: var(--kk-font-size-xs); color: var(--el-text-color-secondary); }
.di-stat--wide b { font-size: var(--kk-font-size-body); }
.di-issues { border: 1px solid var(--el-color-danger-light-7); border-radius: var(--kk-radius-control); padding: 8px 10px; }
.di-issue { display: flex; gap: 10px; font-size: var(--kk-font-size-sm); color: var(--el-color-danger); line-height: 1.8; }
.di-issue-row { flex: none; color: var(--el-text-color-secondary); }
.di-warnings { font-size: var(--kk-font-size-sm); color: var(--el-color-warning-dark-2); line-height: 1.8; }
.di-section-title {
  display: flex; align-items: center; gap: 10px; margin: 16px 0 8px;
  font-size: var(--kk-font-size-body); font-weight: 600;
}
.di-dirty { font-size: var(--kk-font-size-xs); font-weight: 400; color: var(--el-color-warning); }
.di-map-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px 16px; }
.di-map-row { display: flex; align-items: center; gap: 8px; }
.di-map-name { width: 108px; flex: none; font-size: var(--kk-font-size-sm); color: var(--el-text-color-regular); }
.di-map-name em { font-style: normal; color: var(--el-color-danger); font-size: var(--kk-font-size-2xs); margin-left: 4px; }
.di-map-select { flex: 1; }
.di-table { margin-top: 4px; }
.di-datasets-title { border-top: 1px solid var(--el-border-color-lighter); padding-top: 14px; }
.di-empty { font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); }
.di-dataset {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 8px 10px; border: 1px solid var(--el-border-color-lighter); border-radius: var(--kk-radius-control);
  margin-bottom: 8px;
}
.di-dataset-main { min-width: 0; }
.di-dataset-name { font-size: var(--kk-font-size-body); font-weight: 500; }
.di-dataset-meta { font-size: var(--kk-font-size-xs); color: var(--el-text-color-secondary); margin-top: 2px; }
.di-dataset-warn { color: var(--el-color-warning); }
</style>
