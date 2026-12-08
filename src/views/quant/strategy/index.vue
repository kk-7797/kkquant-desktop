<template>
  <div class="page-container">
    <BreadcrumbNav />
    <TitleArea title="策略管理">
      <template #extra>
        <el-tag type="info" effect="plain" size="small">
          策略开发请前往「量化开发工作台」，本页用于发布/下线/删除
        </el-tag>
      </template>
    </TitleArea>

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

    <DataTable :data="tableData" :loading="loading" stripe @refresh="loadData">
      <template #toolbar>
        <el-button type="primary" :icon="EditPen" @click="goDevStudio()">
          前往开发工作台
        </el-button>
        <el-button :icon="Refresh" @click="loadData">刷新</el-button>
      </template>

      <el-table-column label="ID" prop="strategyId" width="80" align="center" />
      <el-table-column label="策略名称" prop="strategyName" min-width="160" show-overflow-tooltip />
      <el-table-column label="编码" prop="strategyCode" width="140" show-overflow-tooltip />
      <el-table-column label="类型" width="100" align="center">
        <template #default="{ row }">
          <span v-if="row.strategyType">{{ row.strategyType }}</span>
          <span v-else class="text-muted">-</span>
        </template>
      </el-table-column>
      <el-table-column label="来源" width="90" align="center">
        <template #default="{ row }">
          <el-tag v-if="row.strategySource" type="primary" size="small">源码</el-tag>
          <el-tag v-else type="info" size="small">内置</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="版本" width="90" align="center">
        <template #default="{ row }">
          <span class="version-badge">v{{ row.currentVersion || '-' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="100" align="center">
        <template #default="{ row }">
          <el-tag :type="statusTagType(row.status)" size="small">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="创建时间" prop="createTime" width="160" />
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

    <el-dialog v-model="detailVisible" title="策略详情" width="900px" @closed="activeDetailTab = 'info'">
      <el-tabs v-model="activeDetailTab">
        <el-tab-pane label="基本信息" name="info">
          <div class="strategy-info-row">
            <div class="strategy-name-tag">
              <span class="strategy-name-text">{{ detail.strategyName }}</span>
              <el-tag :type="statusTagType(detail.status)" size="small">{{ statusLabel(detail.status) }}</el-tag>
            </div>
            <div class="strategy-meta-row">
              <div class="meta-item"><span class="m-label">ID</span><span class="m-val">{{ detail.strategyId }}</span></div>
              <div class="meta-item"><span class="m-label">编码</span><span class="m-val mono">{{ detail.strategyCode || '-' }}</span></div>
              <div class="meta-item"><span class="m-label">版本</span><span class="m-val version-badge">v{{ detail.currentVersion || '-' }}</span></div>
              <div class="meta-item"><span class="m-label">类型</span><span class="m-val">{{ detail.strategyType || '-' }}</span></div>
              <div class="meta-item"><span class="m-label">市场</span><span class="m-val">{{ detail.market || '-' }}</span></div>
              <div class="meta-item"><span class="m-label">频率</span><span class="m-val">{{ detail.frequency || '-' }}</span></div>
              <div class="meta-item"><span class="m-label">Python类</span><span class="m-val mono">{{ detail.pythonClass || '-' }}</span></div>
              <div class="meta-item"><span class="m-label">创建时间</span><span class="m-val">{{ detail.createTime }}</span></div>
              <div class="meta-item"><span class="m-label">更新时间</span><span class="m-val">{{ detail.updateTime }}</span></div>
            </div>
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

        <el-tab-pane label="执行计划" name="schedule">
          <div class="schedule-config">
            <div class="schedule-row">
              <div class="schedule-item">
                <div class="schedule-label">任务分组</div>
                <el-select v-model="scheduleForm.jobGroup" placeholder="选择分组" style="width:160px" clearable aria-label="选择分组">
                  <el-option label="默认分组" value="DEFAULT" />
                  <el-option label="日频策略" value="DAILY" />
                  <el-option label="分钟策略" value="MINUTE" />
                  <el-option label="事件驱动" value="EVENT" />
                </el-select>
              </div>
              <div class="schedule-item">
                <div class="schedule-label">Cron</div>
                <el-input v-model="scheduleForm.cronExpression" placeholder="如: 0 30 15 * * ?" style="width:200px" clearable aria-label="如: 0 30 15 * * ?" />
              </div>
              <div class="schedule-item">
                <div class="schedule-label">最近触发</div>
                <span class="cron-hint">{{ nextRunTime || '未配置' }}</span>
              </div>
            </div>
            <div class="schedule-row">
              <div class="schedule-item">
                <div class="schedule-label">并发</div>
                <el-radio-group v-model="scheduleForm.concurrent">
                  <el-radio value="0">允许</el-radio>
                  <el-radio value="1">禁止</el-radio>
                </el-radio-group>
              </div>
              <div class="schedule-item">
                <div class="schedule-label">超时</div>
                <el-input-number v-model="scheduleForm.timeout" :min="0" :step="60" style="width:120px" aria-label="超时" />
              </div>
              <div class="schedule-item">
                <div class="schedule-label">重试</div>
                <el-input-number v-model="scheduleForm.retryCount" :min="0" :max="5" style="width:100px" aria-label="重试次数" />
              </div>
            </div>
            <div class="schedule-actions">
              <el-button type="primary" :loading="savingSchedule" @click="handleSaveSchedule">
                <el-icon aria-hidden="true"><Setting /></el-icon> 保存调度
              </el-button>
              <el-button type="success" :loading="triggering" @click="handleTriggerNow">
                <el-icon aria-hidden="true"><VideoPlay /></el-icon> 立即执行
              </el-button>
              <el-button v-if="linkedJobId" type="danger" plain :loading="removingSchedule" @click="handleRemoveSchedule">
                <el-icon aria-hidden="true"><Delete /></el-icon> 取消调度
              </el-button>
            </div>
          </div>
          <div class="recent-backtest">
            <div class="section-title">最近回测记录</div>
            <el-table :data="recentBacktests" v-loading="backtestLoading" stripe size="small">
              <el-table-column label="任务ID" prop="taskId" width="90" align="center" />
              <el-table-column label="回测区间" min-width="170">
                <template #default="{ row }">{{ row.startDate }} ~ {{ row.endDate }}</template>
              </el-table-column>
              <el-table-column label="状态" width="90" align="center">
                <template #default="{ row }">
                  <el-tag :type="backtestStatusTag(row.status)" size="small">{{ backtestStatusLabel(row.status) }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column label="完成时间" prop="finishAt" width="170" />
            </el-table>
            <StateBlock v-if="!backtestLoading && recentBacktests.length === 0" type="empty" title="暂无回测记录" />
          </div>
        </el-tab-pane>

        <el-tab-pane label="绩效可视化" name="perf">
          <StrategyPerfChart
            :strategy-id="detail.strategyId"
            :backtests="recentBacktests"
          />
        </el-tab-pane>
      </el-tabs>
      <template #footer>
        <el-button @click="detailVisible = false">关闭</el-button>
        <el-button v-permission="['quant:devstudio:save']" type="primary" @click="goDevStudio(detail)">前往工作台编辑</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, EditPen, Setting, VideoPlay, Delete } from '@element-plus/icons-vue'
import {
  getStrategyList, getStrategy, deleteStrategy, publishStrategy, deprecateStrategy,
  getBacktestList, type QuantStrategy, type QuantBacktestTask
} from '@/api/modules/quant'
import { getJobPage, addJob, updateJob, deleteJob, triggerJob, type SysJob } from '@/api/modules/scheduler'
import StateBlock from '@/components/common/StateBlock.vue'
import BreadcrumbNav from '@/components/business/BreadcrumbNav.vue'
import StrategyPerfChart from './components/StrategyPerfChart.vue'

const router = useRouter()
const loading = ref(false)
const tableData = ref<QuantStrategy[]>([])
const total = ref(0)

const queryParams = reactive({ pageNum: 1, pageSize: 10, name: '', status: '' })

const statusTagType = (s?: string): 'info' | 'success' | 'warning' => {
  const m: Record<string, 'info' | 'success' | 'warning'> = { DRAFT: 'info', PUBLISHED: 'success', DEPRECATED: 'warning' }
  return m[s || ''] || 'info'
}
const statusLabel = (s?: string) => {
  const m: Record<string, string> = { DRAFT: '草稿', PUBLISHED: '已发布', DEPRECATED: '已下线' }
  return m[s || ''] || s || '-'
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
function handleQuery() { queryParams.pageNum = 1; loadData() }
function resetQuery() { queryParams.name = ''; queryParams.status = ''; queryParams.pageNum = 1; loadData() }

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
const scheduleForm = reactive({ jobGroup: 'DAILY', cronExpression: '', concurrent: '0', timeout: 3600, retryCount: 1 })
const savingSchedule = ref(false)
const triggering = ref(false)
const removingSchedule = ref(false)
const linkedJobId = ref<number | null>(null)
const recentBacktests = ref<QuantBacktestTask[]>([])
const backtestLoading = ref(false)
const nextRunTime = ref('')

function parseCronNextRun(cron: string): string {
  if (!cron) return ''
  try {
    const m = cron.match(/(\d+)\s+(\d+)\s+(\d+)/)
    if (!m) return '按配置的cron触发'
    const [, sec, min, hour] = m.map(Number)
    const next = new Date()
    next.setHours(hour || 0, min || 0, sec || 0, 0)
    if (next <= new Date()) next.setDate(next.getDate() + 1)
    return next.toLocaleString('zh-CN')
  } catch { return '按配置的cron触发' }
}

async function loadLinkedJob(sid: number) {
  try {
    const res = await getJobPage({ jobGroup: 'QUANT', pageSize: 100 })
    const jobs: SysJob[] = res.data?.data?.records || []
    const linked = jobs.find(j => j.invokeTarget?.includes(`strategyId=${sid}`))
    if (linked) {
      linkedJobId.value = linked.jobId!
      scheduleForm.jobGroup = linked.jobGroup || 'DAILY'
      scheduleForm.cronExpression = linked.cronExpression || ''
      scheduleForm.concurrent = linked.concurrent || '0'
      scheduleForm.timeout = linked.timeout || 3600
      scheduleForm.retryCount = linked.retryCount || 1
      nextRunTime.value = parseCronNextRun(scheduleForm.cronExpression)
    } else {
      linkedJobId.value = null
      scheduleForm.cronExpression = ''
      nextRunTime.value = ''
    }
  } catch { linkedJobId.value = null }
}

async function loadRecentBacktests(sid: number) {
  backtestLoading.value = true
  try {
    const res = await getBacktestList({ strategyId: sid, pageNum: 1, pageSize: 5 })
    recentBacktests.value = res.data?.data?.records || []
  } catch { recentBacktests.value = [] }
  finally { backtestLoading.value = false }
}

async function handleView(row: QuantStrategy) {
  try {
    const res = await getStrategy(row.strategyId!)
    detail.value = res.data?.data || res.data || row
  } catch { detail.value = row }
  activeDetailTab.value = 'info'
  detailVisible.value = true
  if (row.strategyId) { loadLinkedJob(row.strategyId); loadRecentBacktests(row.strategyId) }
}

async function handleSaveSchedule() {
  if (!detail.value.strategyId || !scheduleForm.cronExpression) { ElMessage.warning('请填写 Cron 表达式'); return }
  savingSchedule.value = true
  try {
    const jobData: Partial<SysJob> = {
      jobName: `量化策略_${detail.value.strategyName}`,
      jobGroup: scheduleForm.jobGroup, invokeTarget: `quantStrategyRun(${detail.value.strategyId})`,
      jobType: 'JAVA', cronExpression: scheduleForm.cronExpression,
      concurrent: scheduleForm.concurrent, timeout: scheduleForm.timeout,
      retryCount: scheduleForm.retryCount, misfirePolicy: 'DO_NOTHING',
      remark: `关联策略 ${detail.value.strategyId}`
    }
    if (linkedJobId.value) { await updateJob({ ...jobData, jobId: linkedJobId.value } as SysJob); ElMessage.success('已更新') }
    else { await addJob(jobData as SysJob); ElMessage.success('已保存') }
    nextRunTime.value = parseCronNextRun(scheduleForm.cronExpression)
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '保存失败') }
  finally { savingSchedule.value = false }
}

async function handleTriggerNow() {
  if (!detail.value.strategyId) return
  triggering.value = true
  try {
    if (linkedJobId.value) { await triggerJob(linkedJobId.value); ElMessage.success('已触发') }
    else {
      const { submitBacktest } = await import('@/api/modules/quant')
      await submitBacktest({ strategyId: detail.value.strategyId as number, startDate: getDefaultStartDate(), endDate: getDefaultEndDate(), initialCapital: 1000000 })
      ElMessage.success('回测已提交')
      loadRecentBacktests(detail.value.strategyId!)
    }
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '执行失败') }
  finally { triggering.value = false }
}

async function handleRemoveSchedule() {
  if (!linkedJobId.value) return
  try {
    await ElMessageBox.confirm('确认取消调度？', '提示', { type: 'warning' })
    await deleteJob(linkedJobId.value)
    linkedJobId.value = null
    scheduleForm.cronExpression = ''
    nextRunTime.value = ''
    ElMessage.success('已取消')
  } catch { /* ignore */ }
}
function getDefaultStartDate(): string { const d = new Date(); d.setMonth(d.getMonth() - 1); return d.toISOString().slice(0, 10) }
function getDefaultEndDate(): string { return new Date().toISOString().slice(0, 10) }
function backtestStatusTag(s?: string): 'info' | 'success' | 'warning' | 'primary' | 'danger' {
  const m: Record<string, any> = { QUEUED: 'info', RUNNING: 'primary', DONE: 'success', FAILED: 'danger' }
  return m[s || ''] || 'info'
}
function backtestStatusLabel(s?: string) {
  const m: Record<string, string> = { QUEUED: '排队中', RUNNING: '运行中', DONE: '完成', FAILED: '失败' }
  return m[s || ''] || s || '-'
}
const parsedParams = computed(() => {
  if (!detail.value.paramsSchema) return null
  try { return typeof detail.value.paramsSchema === 'string' ? JSON.parse(detail.value.paramsSchema) : detail.value.paramsSchema }
  catch { return null }
})
async function handlePublish(row: QuantStrategy) {
  await ElMessageBox.confirm(`确定发布「${row.strategyName}」？`, '提示', { type: 'warning' })
  try { await publishStrategy(row.strategyId!); ElMessage.success('发布成功'); loadData() }
  catch { ElMessage.error('发布失败') }
}
async function handleDeprecate(row: QuantStrategy) {
  await ElMessageBox.confirm(`确定下线「${row.strategyName}」？`, '提示', { type: 'warning' })
  try { await deprecateStrategy(row.strategyId!); ElMessage.success('下线成功'); loadData() }
  catch { ElMessage.error('下线失败') }
}
async function handleDelete(row: QuantStrategy) {
  await ElMessageBox.confirm(`确定删除「${row.strategyName}」？`, '提示', { type: 'warning' })
  try { await deleteStrategy(row.strategyId!); ElMessage.success('删除成功'); loadData() }
  catch { ElMessage.error('删除失败') }
}
onMounted(() => { loadData() })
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
.schedule-config { background: var(--el-bg-color-page); border: 1px solid var(--el-border-color-light); border-radius: var(--kk-radius-card-sm); padding: 16px 20px; margin-bottom: 16px; }
.schedule-row { display: flex; align-items: center; flex-wrap: wrap; gap: 16px; margin-bottom: 12px; }
.schedule-item { display: flex; align-items: center; gap: 8px; }
.schedule-label { font-size: var(--kk-font-size-body); color: var(--kk-text-secondary); white-space: nowrap; min-width: 64px; }
.cron-hint { font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); font-style: italic; }
.schedule-actions { display: flex; gap: 10px; flex-wrap: wrap; padding-top: 4px; }
.recent-backtest { margin-top: 4px; }
</style>
