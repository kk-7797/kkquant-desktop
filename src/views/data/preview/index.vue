<template>
  <div class="data-preview-page">
    <TitleArea title="数据预览" subtitle="数据源表结构 / 样本 / SQL / K线 查询（DataPreviewController /data/preview/v1）" />

    <el-card shadow="never">
      <div class="source-bar">
        <el-select v-model="sourceCode" filterable placeholder="选择数据源" style="width:320px" @change="onSourceChange">
          <el-option v-for="s in sourceOptions" :key="s.sourceCode" :label="`${s.sourceName}（${s.sourceCode}）`" :value="s.sourceCode" />
        </el-select>
        <el-button :icon="Refresh" :loading="sourceLoading" @click="loadSources">刷新数据源</el-button>
      </div>

      <StateBlock v-if="sourceError" type="error" :title="`数据源加载失败：${sourceError}`">
        <el-button type="primary" @click="loadSources">重试</el-button>
      </StateBlock>

      <template v-else>
      <el-alert v-if="!sourceCode" type="info" :closable="false" class="mt">请先选择数据源。</el-alert>

      <el-alert v-if="actionError" type="error" :closable="false" class="mt" :title="`查询失败：${actionError}`" />

      <template v-else>
        <el-tabs v-model="mode" class="mt">
          <el-tab-pane label="表结构" name="schema">
            <div class="toolbar">
              <el-button type="primary" :icon="Search" :loading="loading" @click="loadSchema">加载表结构</el-button>
            </div>
            <DataTable :data="schemaTables" :loading="loading" stripe>
              <el-table-column type="expand">
                <template #default="{ row }">
                  <el-table :data="row.columns" size="small" style="width:100%">
                    <el-table-column prop="columnName" label="列名" width="200" />
                    <el-table-column prop="dataType" label="类型" width="160" />
                    <el-table-column prop="columnComment" label="注释" min-width="200" />
                    <el-table-column prop="nullable" label="可空" width="90">
                      <template #default="{ row: c }"><el-tag size="small">{{ c.nullable ? '是' : '否' }}</el-tag></template>
                    </el-table-column>
                    <el-table-column prop="primaryKey" label="主键" width="90">
                      <template #default="{ row: c }"><el-tag :type="c.primaryKey ? 'warning' : 'info'" size="small">{{ c.primaryKey ? '是' : '否' }}</el-tag></template>
                    </el-table-column>
                  </el-table>
                </template>
              </el-table-column>
              <el-table-column prop="tableName" label="表名" min-width="220" />
              <el-table-column prop="tableComment" label="注释" min-width="260" show-overflow-tooltip />
            </DataTable>
          </el-tab-pane>

          <el-tab-pane label="样本数据" name="sample">
            <div class="toolbar">
              <el-input v-model="sampleTable" placeholder="表名" clearable style="width:220px" @keyup.enter="loadSample" />
              <el-button type="primary" :icon="Search" :loading="loading" @click="loadSample">查询</el-button>
            </div>
            <ResultTable :columns="resultColumns" :rows="resultRows" :loading="loading" :total="resultTotal" />
          </el-tab-pane>

          <el-tab-pane label="SQL 查询" name="sql">
            <div class="toolbar">
              <el-input v-model="sqlText" type="textarea" :rows="4" placeholder="SELECT * FROM ..." style="width:100%" />
            </div>
            <div class="toolbar">
              <el-button type="primary" :icon="Search" :loading="loading" @click="runSql">执行（仅 SELECT）</el-button>
              <el-button :icon="Download" :loading="exporting" @click="doExport">导出</el-button>
            </div>
            <ResultTable :columns="resultColumns" :rows="resultRows" :loading="loading" :total="resultTotal" />
          </el-tab-pane>

          <el-tab-pane label="K线" name="kline">
            <div class="toolbar">
              <el-input v-model="klineSymbol" placeholder="标的，如 600519.SH" clearable style="width:200px" @keyup.enter="loadKline" />
              <el-select v-model="klinePeriod" style="width:140px">
                <el-option label="日线" value="daily" /><el-option label="周线" value="weekly" /><el-option label="月线" value="monthly" /><el-option label="分钟" value="minute" />
              </el-select>
              <el-input-number v-model="klineCount" :min="1" :max="1000" style="width:140px" />
              <el-button type="primary" :icon="Search" :loading="loading" @click="loadKline">查询</el-button>
            </div>
            <DataTable :data="klineRows" :loading="loading" stripe>
              <el-table-column prop="timestamp" label="时间" width="160" />
              <el-table-column prop="open" label="开" width="100" />
              <el-table-column prop="high" label="高" width="100" />
              <el-table-column prop="low" label="低" width="100" />
              <el-table-column prop="close" label="收" width="100" />
              <el-table-column prop="volume" label="量" width="120" />
            </DataTable>
          </el-tab-pane>
        </el-tabs>
      </template>
      </template>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Search, Refresh, Download } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  dataSourcePage, previewSchema, previewSample, previewSql, previewKline, previewExport
} from '@/api/modules/data'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import ResultTable from '@/components/business/ResultTable.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'DataPreviewIndex' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const sourceCode = ref('')
const sourceOptions = ref<any[]>([])
const sourceLoading = ref(false)
const sourceError = ref('')
const actionError = ref('')

const mode = ref('schema')
const loading = ref(false)
const schemaTables = ref<any[]>([])

const sampleTable = ref('')
const sqlText = ref('')
const exporting = ref(false)

const resultColumns = ref<string[]>([])
const resultRows = ref<any[]>([])
const resultTotal = ref(0)

const klineSymbol = ref('')
const klinePeriod = ref('daily')
const klineCount = ref(100)
const klineRows = ref<any[]>([])

async function loadSources() {
  sourceLoading.value = true
  sourceError.value = ''
  try {
    const r = await dataSourcePage({ pageNum: 1, pageSize: 200 })
    const d = (r as any)?.data?.data
    sourceOptions.value = d?.records || []
  } catch (e) {
    sourceOptions.value = []
    sourceError.value = errText(e, '数据源加载失败')
  } finally { sourceLoading.value = false }
}
function onSourceChange() {
  actionError.value = ''
  schemaTables.value = []
  resultColumns.value = []
  resultRows.value = []
  klineRows.value = []
}
async function loadSchema() {
  if (!sourceCode.value) return
  loading.value = true
  actionError.value = ''
  try {
    const r = await previewSchema(sourceCode.value)
    schemaTables.value = (r as any)?.data?.data || []
  } catch (e) {
    schemaTables.value = []
    actionError.value = errText(e, '表结构加载失败')
  } finally { loading.value = false }
}
async function loadSample() {
  if (!sourceCode.value || !sampleTable.value) { ElMessage.warning('请选择数据源并输入表名'); return }
  loading.value = true
  actionError.value = ''
  try {
    const r = await previewSample(sourceCode.value, sampleTable.value, 1, 100)
    const res = (r as any)?.data?.data || {}
    resultColumns.value = res.columns || []
    resultRows.value = res.rows || []
    resultTotal.value = res.total ?? resultRows.value.length
  } catch (e) {
    resultColumns.value = []
    resultRows.value = []
    resultTotal.value = 0
    actionError.value = errText(e, '样本数据加载失败')
  } finally { loading.value = false }
}
async function runSql() {
  if (!sourceCode.value || !sqlText.value.trim()) { ElMessage.warning('请选择数据源并输入 SQL'); return }
  if (!/^\s*select/i.test(sqlText.value)) { ElMessage.warning('仅支持 SELECT 查询'); return }
  loading.value = true
  actionError.value = ''
  try {
    const r = await previewSql(sourceCode.value, sqlText.value)
    const res = (r as any)?.data?.data || {}
    resultColumns.value = res.columns || []
    resultRows.value = res.rows || []
    resultTotal.value = res.total ?? resultRows.value.length
    if (res.truncated) ElMessage.warning('结果已截断，仅返回部分数据')
  } catch (e) {
    resultColumns.value = []
    resultRows.value = []
    resultTotal.value = 0
    actionError.value = errText(e, 'SQL 查询失败')
  } finally { loading.value = false }
}
async function doExport() {
  if (!sourceCode.value || !sqlText.value.trim()) { ElMessage.warning('请先输入 SQL'); return }
  exporting.value = true
  actionError.value = ''
  try {
    const r = await previewExport(sourceCode.value, 'csv', sqlText.value)
    ElMessage.success('已创建导出任务：' + ((r as any)?.data?.data || ''))
  } catch (e) {
    actionError.value = errText(e, '导出失败')
  } finally { exporting.value = false }
}
async function loadKline() {
  if (!sourceCode.value || !klineSymbol.value) { ElMessage.warning('请选择数据源并输入标的'); return }
  loading.value = true
  actionError.value = ''
  try {
    const r = await previewKline(sourceCode.value, klineSymbol.value, klinePeriod.value, klineCount.value)
    const vo = (r as any)?.data?.data || {}
    klineRows.value = vo.items || []
  } catch (e) {
    klineRows.value = []
    actionError.value = errText(e, 'K线加载失败')
  } finally { loading.value = false }
}

onMounted(loadSources)
</script>

<style scoped>
.data-preview-page { padding: 20px; }
.source-bar { display: flex; gap: 12px; align-items: center; }
.mt { margin-top: 16px; }
.toolbar { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
