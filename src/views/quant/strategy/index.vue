<template>
  <div class="page-container">
    <PageHeader title="策略管理" description="策略发布 / 下线 / 删除；策略开发请前往「量化开发工作台」">
      <template #actions>
        <el-button type="primary" :icon="EditPen" @click="goDevStudio()">
          前往开发工作台
        </el-button>
        <el-button :icon="Refresh" @click="loadData">刷新</el-button>
      </template>
    </PageHeader>

    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
      <el-form-item label="策略名称">
        <el-input v-model="queryParams.name" placeholder="请输入" clearable style="width:160px" @keyup.enter="handleQuery" aria-label="请输入" />
      </el-form-item>
      <el-form-item label="状态">
        <el-select v-model="queryParams.status" placeholder="全部" clearable style="width:120px" aria-label="全部">
          <el-option label="草稿" value="DRAFT" />
          <el-option label="已发布" value="PUBLISHED" />
          <el-option label="已下线" value="DEPRECATED" />
        </el-select>
      </el-form-item>
    </SearchArea>

    <DataTable :data="tableData" :loading="loading" :density="density" stripe @refresh="loadData">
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
      <el-table-column label="ID" prop="strategyId" width="80" align="center" />
      <el-table-column label="策略名称" prop="strategyName" min-width="160" show-overflow-tooltip />
      <el-table-column v-if="!isHidden('strategyCode')" label="编码" prop="strategyCode" width="140" show-overflow-tooltip />
      <el-table-column v-if="!isHidden('strategyType')" label="类型" width="100" align="center">
        <template #default="{ row }">
          <span v-if="row.strategyType">{{ row.strategyType }}</span>
          <span v-else class="text-muted">—</span>
        </template>
      </el-table-column>
      <el-table-column v-if="!isHidden('strategySource')" label="来源" width="90" align="center">
        <template #default="{ row }">
          <el-tag v-if="row.strategySource" type="primary" size="small">源码</el-tag>
          <el-tag v-else type="info" size="small">内置</el-tag>
        </template>
      </el-table-column>
      <el-table-column v-if="!isHidden('currentVersion')" label="版本" width="90" align="center">
        <template #default="{ row }">
          <span class="version-badge">v{{ row.currentVersion || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="100" align="center">
        <template #default="{ row }">
          <StatusTag :status="row.status" :map="STATUS_MAP" />
        </template>
      </el-table-column>
      <el-table-column v-if="!isHidden('runningInstanceCount')" label="在跑实例" width="100" align="center">
        <template #default="{ row }">
          <span v-if="typeof row.runningInstanceCount === 'number'">{{ row.runningInstanceCount }}</span>
          <span v-else class="text-muted">—</span>
        </template>
      </el-table-column>
      <el-table-column v-if="!isHidden('lastBacktestReturn')" label="最近回测收益" width="130" align="right">
        <template #default="{ row }">{{ fmtRatioPct(row.lastBacktestReturn) }}</template>
      </el-table-column>
      <el-table-column v-if="!isHidden('lastBacktestSharpe')" label="夏普" width="90" align="right">
        <template #default="{ row }">{{ fmtRatioNum(row.lastBacktestSharpe) }}</template>
      </el-table-column>
      <el-table-column v-if="!isHidden('lastBacktestMaxDrawdown')" label="最大回撤" width="110" align="right">
        <template #default="{ row }">{{ fmtRatioPct(row.lastBacktestMaxDrawdown) }}</template>
      </el-table-column>
      <el-table-column v-if="!isHidden('createTime')" label="创建时间" prop="createTime" width="160" />
      <el-table-column label="操作" width="300" align="center" fixed="right">
        <template #default="{ row }">
          <el-button v-permission="['quant:strategy:get']" link type="primary" @click="handleView(row)">详情</el-button>
          <el-button v-permission="['quant:devstudio:save']" link type="primary" @click="goDevStudio(row)">编辑</el-button>
          <el-button v-permission="['quant:backtest:submit']" link type="primary" @click="goBacktest(row)">回测</el-button>
          <el-button v-if="row.status === 'DRAFT'" v-permission="['quant:strategy:publish']" link type="success" @click="handlePublish(row)">发布</el-button>
          <el-button v-if="row.status === 'PUBLISHED'" v-permission="['quant:strategy:publish']" link type="warning" @click="handleDeprecate(row)">下线</el-button>
          <el-button v-permission="['quant:strategy:delete']" link type="danger" @click="handleDelete(row)">删除</el-button>
        </template>
      </el-table-column>
    </DataTable>

    <PaginationBar
      v-model:current-page="queryParams.pageNum"
      v-model:page-size="queryParams.pageSize"
      :total="total"
      @change="loadData"
    />

    <el-drawer
      v-model="detailVisible"
      :title="`策略详情 — ${detail.strategyName || detail.strategyId || ''}`"
      direction="rtl"
      size="60%"
      :append-to-body="true"
      @closed="activeDetailTab = 'info'"
    >
      <el-alert v-if="detailLoadError" type="warning" :closable="false" show-icon style="margin-bottom: 12px" :title="`策略最新详情读取失败：${detailLoadError}`">
        <el-button size="small" @click="handleView(detail)">重试</el-button>
      </el-alert>
      <el-tabs v-model="activeDetailTab">
        <el-tab-pane label="基本信息" name="info">
          <div class="strategy-info-row">
            <div class="strategy-name-tag">
              <span class="strategy-name-text">{{ detail.strategyName }}</span>
              <StatusTag :status="detail.status" :map="STATUS_MAP" />
            </div>
            <div class="strategy-meta-row">
              <div class="meta-item"><span class="m-label">ID</span><span class="m-val">{{ detail.strategyId }}</span></div>
              <div class="meta-item"><span class="m-label">编码</span><span class="m-val mono">{{ detail.strategyCode || '—' }}</span></div>
              <div class="meta-item"><span class="m-label">版本</span><span class="m-val version-badge">v{{ detail.currentVersion || '—' }}</span></div>
              <div class="meta-item"><span class="m-label">类型</span><span class="m-val">{{ detail.strategyType || '—' }}</span></div>
              <div class="meta-item"><span class="m-label">在跑实例</span><span class="m-val">{{ typeof detail.runningInstanceCount === 'number' ? detail.runningInstanceCount : '—' }}</span></div>
              <div class="meta-item"><span class="m-label">最近回测收益</span><span class="m-val">{{ fmtRatioPct(detail.lastBacktestReturn) }}</span></div>
              <div class="meta-item"><span class="m-label">最近回测夏普</span><span class="m-val">{{ fmtRatioNum(detail.lastBacktestSharpe) }}</span></div>
              <div class="meta-item"><span class="m-label">最近回测回撤</span><span class="m-val">{{ fmtRatioPct(detail.lastBacktestMaxDrawdown) }}</span></div>
              <div class="meta-item"><span class="m-label">市场</span><span class="m-val">{{ detail.market || '—' }}</span></div>
              <div class="meta-item"><span class="m-label">频率</span><span class="m-val">{{ detail.frequency || '—' }}</span></div>
              <div class="meta-item"><span class="m-label">Python类</span><span class="m-val mono">{{ detail.pythonClass || '—' }}</span></div>
              <div class="meta-item"><span class="m-label">创建时间</span><span class="m-val">{{ detail.createTime || '—' }}</span></div>
              <div class="meta-item"><span class="m-label">更新时间</span><span class="m-val">{{ detail.updateTime || '—' }}</span></div>
            </div>
            <p class="version-timeline-note">编辑 / 复制 / 发布 / 下线策略时会自动生成版本快照，可在「版本历史」页签查看。</p>
          </div>
          <div v-if="detail.strategySource" class="source-section">
            <div class="section-title">策略源码</div>
            <pre class="code-preview">{{ detail.strategySource }}</pre>
          </div>
          <div v-if="detail.description" class="desc-section">
            <div class="section-title">策略描述</div>
            <div class="desc-text">{{ detail.description }}</div>
          </div>
          <div v-if="parsedParams" class="params-section">
            <div class="section-title">参数配置</div>
            <div class="params-grid">
              <div v-for="(param, key) in parsedParams" :key="key" class="param-card">
                <div class="param-name">{{ key }}</div>
                <div class="param-value">{{ param.default ?? param.value ?? param }}</div>
                <div class="param-type">{{ param.type ?? typeof param }}</div>
              </div>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane label="回测记录" name="schedule">
          <el-alert
            type="info"
            :closable="false"
            show-icon
            class="schedule-unavailable"
            title="策略定时调度暂未接入后端任务执行器。当前页面不再写入无效的调度任务，如需运行请在「实例管理」中启动策略实例。"
          />
          <div class="recent-backtest">
            <div class="section-title">最近回测记录</div>
            <StateBlock v-if="recentBacktestsError" type="error" :title="`最近回测记录加载失败：${recentBacktestsError}`">
              <el-button type="primary" size="small" @click="loadRecentBacktests(detail.strategyId!)">重试</el-button>
            </StateBlock>
            <el-table v-else :data="recentBacktests" v-loading="backtestLoading" stripe size="small">
              <el-table-column label="任务ID" prop="taskId" width="90" align="center" />
              <el-table-column label="回测区间" min-width="170">
                <template #default="{ row }">{{ row.startDate }} ~ {{ row.endDate }}</template>
              </el-table-column>
              <el-table-column label="状态" width="90" align="center">
                <template #default="{ row }">
                  <StatusTag :status="row.status" :map="BACKTEST_STATUS_MAP" />
                </template>
              </el-table-column>
              <el-table-column label="完成时间" prop="finishAt" width="170" />
            </el-table>
            <StateBlock v-if="!backtestLoading && !recentBacktestsError && recentBacktests.length === 0" type="empty" title="暂无回测记录" />
          </div>
        </el-tab-pane>

        <el-tab-pane label="绩效可视化" name="perf">
          <StrategyPerfChart
            :strategy-id="detail.strategyId"
            :backtests="recentBacktests"
          />
        </el-tab-pane>

        <el-tab-pane label="版本历史" name="versions">
          <div class="version-history">
            <div class="version-toolbar">
              <div class="section-title">版本快照</div>
              <el-button size="small" :loading="versionsLoading" @click="loadVersions(detail.strategyId!)">刷新</el-button>
            </div>
            <StateBlock v-if="versionsError" type="error" :title="`版本历史加载失败：${versionsError}`">
              <el-button type="primary" size="small" @click="loadVersions(detail.strategyId!)">重试</el-button>
            </StateBlock>
            <StateBlock
              v-else-if="!versionsLoading && versions.length === 0"
              type="empty"
              title="暂无版本快照"
              description="创建 / 编辑 / 复制 / 发布 / 下线策略时会自动记录快照"
            />
            <div v-else v-loading="versionsLoading" class="version-list">
              <div v-for="v in versions" :key="v.id" class="version-item" :data-version-no="v.versionNo">
                <div class="version-head">
                  <span class="version-badge">v{{ v.versionNo }}</span>
                  <span class="version-action">{{ actionLabel(v.action) }}</span>
                  <StatusTag v-if="v.status" :status="v.status" :map="STATUS_MAP" />
                  <span class="version-time">{{ v.createTime || '—' }}</span>
                </div>
                <div class="version-summary">{{ v.changeSummary || '—' }}</div>
                <div class="version-meta">
                  策略版本 {{ v.currentVersion || '—' }} · {{ v.strategyName || detail.strategyName || '—' }}
                </div>
                <el-button link type="primary" size="small" @click="openVersion(v)">查看快照</el-button>
              </div>
            </div>
            <div v-if="selectedVersion" class="version-snapshot">
              <div class="version-toolbar">
                <div class="section-title">
                  快照内容 — v{{ selectedVersion.versionNo }}（{{ actionLabel(selectedVersion.action) }}）
                </div>
                <el-button link @click="selectedVersion = null">收起</el-button>
              </div>
              <div class="version-meta">
                编码 {{ selectedVersion.strategyCode || '—' }} · 类型 {{ selectedVersion.strategyType || '—' }} ·
                市场 {{ selectedVersion.market || '—' }} · 频率 {{ selectedVersion.frequency || '—' }} ·
                Python类 {{ selectedVersion.pythonClass || '—' }}
              </div>
              <div v-if="selectedVersion.description" class="desc-section">
                <div class="section-title">策略描述</div>
                <div class="desc-text">{{ selectedVersion.description }}</div>
              </div>
              <div v-if="selectedVersion.strategySource" class="source-section">
                <div class="section-title">策略源码</div>
                <pre class="code-preview">{{ selectedVersion.strategySource }}</pre>
              </div>
              <div v-if="selectedVersion.paramsSchema" class="params-section">
                <div class="section-title">参数结构</div>
                <pre class="code-preview">{{ selectedVersion.paramsSchema }}</pre>
              </div>
              <p v-if="!selectedVersion.strategySource && !selectedVersion.paramsSchema && !selectedVersion.description" class="version-meta">
                该快照未保存源码、参数结构或描述（可能为内置策略或空快照）。
              </p>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane label="网格引擎" name="grid">
          <GridEnginePanel :strategy-id="detail.strategyId" />
        </el-tab-pane>
      </el-tabs>
      <template #footer>
        <el-button @click="detailVisible = false">关闭</el-button>
        <el-button v-permission="['quant:strategy:add']" @click="handleClone(detail)">复制策略</el-button>
        <el-button v-permission="['quant:devstudio:save']" type="primary" @click="goDevStudio(detail)">前往工作台编辑</el-button>
      </template>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, EditPen } from '@element-plus/icons-vue'
import {
  getStrategyList, getStrategy, deleteStrategy, publishStrategy, deprecateStrategy, cloneStrategy,
  getStrategyVersions, getStrategyVersion,
  getBacktestList, type QuantStrategy, type QuantStrategyVersion, type QuantBacktestTask
} from '@/api/modules/quant'
import StateBlock from '@/components/common/StateBlock.vue'
import PageHeader from '@/components/business/PageHeader.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import type { Tone } from '@/utils/personal-workbench'
import StrategyPerfChart from './components/StrategyPerfChart.vue'
import GridEnginePanel from './components/GridEnginePanel.vue'

const router = useRouter()
const route = useRoute()
const loading = ref(false)
const tableData = ref<QuantStrategy[]>([])
const total = ref(0)

const queryParams = reactive({ pageNum: 1, pageSize: 10, name: '', status: '' })

const TABLE_COLUMNS = [
  { key: 'strategyCode', label: '编码' },
  { key: 'strategyType', label: '类型' },
  { key: 'strategySource', label: '来源' },
  { key: 'currentVersion', label: '版本' },
  { key: 'runningInstanceCount', label: '在跑实例' },
  { key: 'lastBacktestReturn', label: '最近回测收益' },
  { key: 'lastBacktestSharpe', label: '夏普' },
  { key: 'lastBacktestMaxDrawdown', label: '最大回撤' },
  { key: 'createTime', label: '创建时间' },
]

/** 比率 → 百分比展示；缺失保持 —，不补 0。 */
function fmtRatioPct(v: number | null | undefined): string {
  if (typeof v !== 'number' || !Number.isFinite(v)) return '—'
  return `${(v * 100).toFixed(2)}%`
}

function fmtRatioNum(v: number | null | undefined): string {
  if (typeof v !== 'number' || !Number.isFinite(v)) return '—'
  return v.toFixed(2)
}
const { density, hidden, isHidden, toggleHidden, setDensity, saveFilter, filter, reset: resetTablePrefs } = useTablePrefs('quant.strategy')

/** 共享策略状态映射：文案与色阶统一走 StatusTag，未知状态回退原始状态词 */
const STATUS_MAP: Record<string, { text: string; tone: Tone }> = {
  DRAFT: { text: '草稿', tone: 'muted' },
  PUBLISHED: { text: '已发布', tone: 'ok' },
  DEPRECATED: { text: '已下线', tone: 'warn' },
}

/** 回测任务状态映射 */
const BACKTEST_STATUS_MAP: Record<string, { text: string; tone: Tone }> = {
  QUEUED: { text: '排队中', tone: 'muted' },
  RUNNING: { text: '运行中', tone: 'warn' },
  DONE: { text: '完成', tone: 'ok' },
  FAILED: { text: '失败', tone: 'error' },
}

async function loadData() {
  loading.value = true
  try {
    const res = await getStrategyList(queryParams)
    const page = res.data?.data || res.data
    tableData.value = page?.records || []
    total.value = page?.total || 0
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '加载策略列表失败') }
  finally { loading.value = false }
}
function handleQuery() {
  queryParams.pageNum = 1
  saveFilter({ name: queryParams.name || '', status: queryParams.status || '' })
  loadData()
}
function resetQuery() {
  queryParams.name = ''
  queryParams.status = ''
  queryParams.pageNum = 1
  saveFilter({ name: '', status: '' })
  loadData()
}
function handleResetPrefs() {
  resetTablePrefs()
  queryParams.name = ''
  queryParams.status = ''
  queryParams.pageNum = 1
  loadData()
}

function goDevStudio(row?: QuantStrategy) {
  if (row?.strategyId) router.push({ path: '/quant/dev-studio', query: { strategyId: row.strategyId } })
  else router.push('/quant/dev-studio')
}

function goBacktest(row: QuantStrategy) {
  router.push({ path: '/quant/backtest', query: { strategyId: row.strategyId } })
}

const detailVisible = ref(false)
const activeDetailTab = ref('info')
const detail = ref<QuantStrategy>({})
const recentBacktests = ref<QuantBacktestTask[]>([])
const backtestLoading = ref(false)
const versions = ref<QuantStrategyVersion[]>([])
const versionsLoading = ref(false)
const versionsError = ref('')
const recentBacktestsError = ref('')
const detailLoadError = ref('')
const selectedVersion = ref<QuantStrategyVersion | null>(null)
function errTextOf(e: unknown, fallback: string) {
  return e instanceof Error && e.message ? e.message : fallback
}

const VERSION_ACTION_LABELS: Record<string, string> = {
  CREATE: '创建策略',
  EDIT: '编辑策略',
  CLONE: '复制策略',
  PUBLISH: '发布策略',
  DEPRECATE: '下线策略',
  DEPLOY: '部署策略',
  SYNC: '本机转存同步',
}
function actionLabel(action?: string): string {
  if (!action) return '—'
  return VERSION_ACTION_LABELS[action] || action
}

async function loadVersions(sid: number) {
  versionsLoading.value = true
  versionsError.value = ''
  try {
    const res = await getStrategyVersions(sid)
    const list = res.data?.data ?? res.data
    versions.value = Array.isArray(list) ? list : []
  } catch (e: unknown) {
    versions.value = []
    versionsError.value = errTextOf(e, '未知错误')
  } finally {
    versionsLoading.value = false
  }
}

async function openVersion(v: QuantStrategyVersion) {
  const sid = detail.value.strategyId ?? v.strategyId
  if (!sid) return
  try {
    const res = await getStrategyVersion(sid, v.id)
    selectedVersion.value = res.data?.data ?? res.data ?? v
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '加载版本快照失败')
  }
}

async function loadRecentBacktests(sid: number) {
  backtestLoading.value = true
  recentBacktestsError.value = ''
  try {
    const res = await getBacktestList({ strategyId: sid, pageNum: 1, pageSize: 5 })
    recentBacktests.value = res.data?.data?.records || []
  } catch (e: unknown) {
    recentBacktests.value = []
    recentBacktestsError.value = errTextOf(e, '未知错误')
  } finally { backtestLoading.value = false }
}

async function handleView(row: QuantStrategy) {
  detailLoadError.value = ''
  try {
    const res = await getStrategy(row.strategyId!)
    detail.value = res.data?.data || res.data || row
  } catch (e: unknown) {
    detail.value = row
    detailLoadError.value = errTextOf(e, '未知错误')
  }
  activeDetailTab.value = 'info'
  selectedVersion.value = null
  detailVisible.value = true
  if (row.strategyId) {
    loadRecentBacktests(row.strategyId)
    loadVersions(row.strategyId)
  }
}
const parsedParams = computed(() => {
  if (!detail.value.paramsSchema) return null
  try { return typeof detail.value.paramsSchema === 'string' ? JSON.parse(detail.value.paramsSchema) : detail.value.paramsSchema }
  catch { return null }
})
async function handleClone(row: QuantStrategy) {
  if (!row.strategyId) return
  try {
    await ElMessageBox.confirm(`确定复制「${row.strategyName}」为新的草稿策略？`, '提示', { type: 'info' })
  } catch {
    return
  }
  try {
    const res = await cloneStrategy(row.strategyId)
    const newId = res.data?.data ?? res.data
    ElMessage.success(newId ? `已复制为草稿策略 #${newId}` : '复制成功')
    detailVisible.value = false
    loadData()
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '复制策略失败')
  }
}
async function handlePublish(row: QuantStrategy) {
  try {
    await ElMessageBox.confirm(`确定发布「${row.strategyName}」？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    await publishStrategy(row.strategyId!)
    ElMessage.success('发布成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error('发布失败：' + errTextOf(e, '未知错误'))
  }
}
async function handleDeprecate(row: QuantStrategy) {
  try {
    await ElMessageBox.confirm(`确定下线「${row.strategyName}」？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deprecateStrategy(row.strategyId!)
    ElMessage.success('下线成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error('下线失败：' + errTextOf(e, '未知错误'))
  }
}
async function handleDelete(row: QuantStrategy) {
  try {
    await ElMessageBox.confirm(`确定删除「${row.strategyName}」？`, '提示', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteStrategy(row.strategyId!)
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error('删除失败：' + errTextOf(e, '未知错误'))
  }
}
onMounted(async () => {
  if (typeof filter.value.name === 'string') queryParams.name = filter.value.name
  if (typeof filter.value.status === 'string') queryParams.status = filter.value.status
  await loadData()
  // B3-6 实体深链：命令面板带 strategyId 进入时直开详情抽屉
  const sid = Number(route.query.strategyId)
  if (Number.isFinite(sid) && sid > 0) {
    const hit = tableData.value.find((row) => row.strategyId === sid)
    await handleView(hit || ({ strategyId: sid } as QuantStrategy))
  }
})
</script>

<style scoped>
.version-badge { display: inline-block; background: var(--kk-brand-bg); color: var(--kk-brand); font-weight: 600; font-size: var(--kk-font-size-sm); padding: 2px 6px; border-radius: var(--kk-radius-xs); font-family: monospace; }
.text-muted { color: var(--el-text-color-secondary); }
.strategy-info-row { background: linear-gradient(135deg, var(--el-bg-color-page) 0%, var(--el-color-primary-light-9) 100%); border: 1px solid var(--el-border-color-light); border-radius: var(--kk-radius-card-sm); padding: 16px 20px; margin-bottom: 16px; }
.strategy-name-tag { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.strategy-name-text { font-size: var(--kk-font-size-xl); font-weight: 700; color: var(--el-text-color-primary); }
.strategy-meta-row { display: grid; grid-template-columns: repeat(3, auto); gap: 6px 32px; }
.meta-item { display: flex; gap: 6px; font-size: var(--kk-font-size-body); }
.m-label { color: var(--el-text-color-secondary); }
.m-val { color: var(--el-text-color-primary); font-weight: 500; }
.m-val.mono { font-family: monospace; font-size: var(--kk-font-size-sm); }
.section-title { font-size: var(--kk-font-size-body); font-weight: 600; color: var(--el-text-color-primary); margin-bottom: 10px; padding-bottom: 8px; border-bottom: 1px solid var(--el-fill-color); }
.source-section, .desc-section, .params-section { margin-bottom: 16px; }
.code-preview { background: var(--kk-code-bg); color: var(--kk-code-fg); padding: 12px 16px; border-radius: var(--kk-radius-sm); font-family: monospace; font-size: var(--kk-font-size-sm); line-height: 1.6; max-height: 300px; overflow: auto; white-space: pre-wrap; word-break: break-all; }
.desc-text { background: var(--el-bg-color-page); border: 1px solid var(--el-border-color-light); border-radius: var(--kk-radius-control); padding: 10px 12px; font-size: var(--kk-font-size-body); color: var(--el-text-color-regular); }
.params-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 10px; }
.param-card { background: var(--el-bg-color-page); border: 1px solid var(--el-border-color-light); border-radius: var(--kk-radius-control); padding: 10px 12px; }
.param-name { font-size: var(--kk-font-size-sm); color: var(--kk-brand); font-weight: 600; margin-bottom: 4px; font-family: monospace; }
.param-value { font-size: var(--kk-font-size-base); color: var(--el-text-color-primary); font-weight: 600; margin-bottom: 2px; }
.param-type { font-size: var(--kk-font-size-xs); color: var(--el-text-color-secondary); }
.schedule-unavailable { margin-bottom: 16px; }
.recent-backtest { margin-top: 4px; }
.version-timeline-note { margin: 12px 0 0; font-size: var(--kk-font-size-sm); color: var(--kk-text-secondary); }
.version-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.version-toolbar .section-title { margin-bottom: 0; flex: 1; }
.version-list { display: flex; flex-direction: column; gap: 10px; margin-top: 12px; }
.version-item { border: 1px solid var(--el-border-color-light); border-radius: var(--kk-radius-control); padding: 10px 14px; background: var(--el-bg-color-page); }
.version-head { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 4px; }
.version-action { font-size: var(--kk-font-size-body); font-weight: 600; color: var(--el-text-color-primary); }
.version-time { margin-left: auto; font-size: var(--kk-font-size-xs); color: var(--kk-text-secondary); }
.version-summary { font-size: var(--kk-font-size-body); color: var(--el-text-color-regular); margin-bottom: 2px; }
.version-meta { font-size: var(--kk-font-size-xs); color: var(--kk-text-secondary); margin-bottom: 4px; }
.version-snapshot { margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--el-border-color-light); }
.version-snapshot .section-title { margin-top: 10px; }
</style>
