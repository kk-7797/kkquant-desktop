<template>
  <div class="page-container">
    <BreadcrumbNav />
    <TitleArea title="回测任务">
      <template #extra>
        <div class="stream-status-bar">
          <span class="stream-dot" :class="streamStatusClass" />
          <span class="stream-text">{{ streamStatusText }}</span>
        </div>
      </template>
    </TitleArea>

    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
      <el-form-item label="策略ID">
        <el-input v-model="queryParams.strategyId" placeholder="请输入" clearable style="width:120px" @keyup.enter="handleQuery" aria-label="请输入" />
      </el-form-item>
      <el-form-item label="状态">
        <el-select v-model="queryParams.status" placeholder="全部" clearable style="width:120px" aria-label="全部">
          <el-option label="排队中" value="QUEUED" />
          <el-option label="运行中" value="RUNNING" />
          <el-option label="成功" value="DONE" />
          <el-option label="失败" value="FAILED" />
        </el-select>
      </el-form-item>
    </SearchArea>

    <DataTable :data="tableData" :loading="loading" :density="density" stripe @refresh="loadData">
      <template #toolbar>
        <el-button v-permission="['quant:backtest:submit']" type="primary" :icon="Plus" @click="handleAdd">启动回测</el-button>
        <el-button v-permission="['quant:backtest:submit']" :icon="DataAnalysis" @click="openSweep">参数扫描</el-button>
        <el-button :icon="Refresh" @click="loadData">刷新</el-button>
        <TablePrefsControl
          :columns="TABLE_COLUMNS"
          :hidden="[...hidden]"
          :density="density"
          @toggle="toggleHidden"
          @update:density="setDensity"
          @reset="handleResetPrefs"
        />
      </template>

      <el-table-column label="任务ID" prop="taskId" width="80" align="center" />
      <el-table-column v-if="!isHidden('strategyId')" label="策略ID" prop="strategyId" width="90" align="center" />
      <el-table-column v-if="!isHidden('strategyVersion')" label="策略版本" prop="strategyVersion" width="100" align="center" />
      <el-table-column label="回测区间" min-width="180">
        <template #default="{ row }">{{ row.startDate }} ~ {{ row.endDate }}</template>
      </el-table-column>
      <el-table-column v-if="!isHidden('initialCapital')" label="初始资金" width="120" align="right">
        <template #default="{ row }">¥{{ formatNumber(row.initialCapital) }}</template>
      </el-table-column>

      <!-- 状态列：RUNNING 时显示实时进度条 -->
      <el-table-column label="状态" width="140" align="center">
        <template #default="{ row }">
          <StatusTag :status="row.status" :map="BACKTEST_STATUS_MAP" />
          <div v-if="row.status === 'RUNNING' && liveProgress[row.taskId!]" class="inline-progress">
            <el-progress
              :percentage="liveProgress[row.taskId!].progress"
              :stroke-width="3"
              :show-text="false"
              :color="liveProgress[row.taskId!].progress >= 100 ? '#67c23a' : '#4D6BFE'"
            />
            <span class="progress-label">
              {{ liveProgress[row.taskId!].processed }}/{{ liveProgress[row.taskId!].total }}
              <span v-if="liveProgress[row.taskId!].estimatedRemainingSeconds !== undefined" class="time-estimate">
                · 剩余约{{ formatRemaining(liveProgress[row.taskId!].estimatedRemainingSeconds) }}
              </span>
            </span>
          </div>
        </template>
      </el-table-column>

      <!-- 实时信号提示：RUNNING 时显示信号计数 -->
      <el-table-column v-if="!isHidden('signalCount')" label="实时信号" width="90" align="center">
        <template #default="{ row }">
          <span v-if="row.status === 'RUNNING' && liveSignalCount[row.taskId!] > 0" class="live-signal-badge">
            <span class="signal-pulse" />
            {{ liveSignalCount[row.taskId!] }}
          </span>
          <span v-else class="signal-count-zero">{{ signalCounts[row.taskId!] ?? '-' }}</span>
        </template>
      </el-table-column>

      <el-table-column v-if="!isHidden('finishAt')" label="完成时间" prop="finishAt" width="170" />
      <el-table-column label="操作" width="200" align="center" fixed="right">
        <template #default="{ row }">
          <el-button v-permission="['quant:backtest:detail']" link type="primary" @click="handleView(row)">详情</el-button>
          <el-button v-permission="['quant:backtest:signals']" link type="primary" @click="handleSignals(row)">信号</el-button>
          <el-button v-permission="['quant:backtest:equity']" link type="primary" @click="handleEquity(row)">净值</el-button>
        </template>
      </el-table-column>
    </DataTable>

    <PaginationBar
      v-model:current-page="queryParams.pageNum"
      v-model:page-size="queryParams.pageSize"
      :total="total"
      @change="loadData"
    />

    <!-- 启动回测抽屉（实时面板） -->
    <el-drawer
      v-model="dialogVisible"
      title="启动回测"
      direction="rtl"
      size="88%"
      :destroy-on-close="false"
    >
      <div class="bt-drawer-body">
        <!-- 左栏：参数 + 进度 + 日志 -->
        <div class="bt-left">
          <el-form ref="formRef" :model="form" label-width="80px" size="small">
            <el-form-item label="回测类型">
              <el-radio-group v-model="form.backtestType" size="small">
                <el-radio-button value="event">事件驱动</el-radio-button>
                <el-radio-button value="vectorized">向量化</el-radio-button>
                <el-radio-button value="llm">LLM辅助</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <el-form-item v-if="form.backtestType === 'llm'" label="策略描述" prop="llmPrompt" :rules="[{ required: true, message: '请输入策略描述' }]">
              <el-input v-model="form.llmPrompt" type="textarea" :rows="3" placeholder="自然语言描述策略，如：双均线交叉，快线5日，慢线20日，金叉买入死叉卖出" style="width:100%" aria-label="策略描述" />
            </el-form-item>
            <el-form-item v-if="form.backtestType === 'llm'" label="策略名称">
              <el-input v-model="form.llmStrategyName" placeholder="建议的策略名称" style="width:100%" aria-label="建议的策略名称" />
            </el-form-item>
            <el-form-item v-if="form.backtestType === 'event'" label="策略" prop="strategyId" :rules="[{ required: true, message: '请选择策略' }]">
              <el-select v-model="form.strategyId" placeholder="请选择策略" filterable style="width:100%" aria-label="请选择策略">
                <el-option
                  v-for="s in strategyOptions"
                  :key="s.strategyId"
                  :label="`${s.strategyId} - ${s.strategyName || ''}`"
                  :value="s.strategyId!"
                />
              </el-select>
            </el-form-item>
            <el-alert
              v-if="strategyOptionsError"
              type="error"
              :closable="false"
              style="margin-bottom:16px"
              :title="`策略列表加载失败：${strategyOptionsError}`"
            >
              <el-button link type="primary" size="small" @click="loadStrategyOptions">重试</el-button>
            </el-alert>
            <el-form-item label="开始日期" prop="startDate" :rules="[{ required: true, message: '请选择开始日期' }]">
              <el-date-picker v-model="form.startDate" type="date" value-format="YYYY-MM-DD" placeholder="开始日期" style="width:100%" />
            </el-form-item>
            <el-form-item label="结束日期" prop="endDate" :rules="[{ required: true, message: '请选择结束日期' }]">
              <el-date-picker v-model="form.endDate" type="date" value-format="YYYY-MM-DD" placeholder="结束日期" style="width:100%" />
            </el-form-item>
            <el-form-item label="初始资金">
              <el-input-number v-model="form.initialCapital" :min="1000" :step="10000" :default-value="1000000" style="width:100%" aria-label="initialCapital" />
            </el-form-item>
            <el-form-item label="手续费">
              <el-input-number v-model="form.commission" :min="0" :step="0.0001" :precision="4" style="width:100%" aria-label="commission" />
            </el-form-item>
            <el-form-item label="滑点">
              <el-input-number v-model="form.slippage" :min="0" :step="0.0001" :precision="4" style="width:100%" aria-label="slippage" />
            </el-form-item>
            <el-form-item label="基准">
              <el-input v-model="form.benchmark" placeholder="如 000300.SH" style="width:100%" aria-label="如 000300.SH" />
            </el-form-item>
            <el-form-item label="备注">
              <el-input v-model="form.note" type="textarea" :rows="2" style="width:100%" aria-label="备注" />
            </el-form-item>
          </el-form>

          <el-button
            type="primary"
            :loading="submitting"
            :icon="VideoPlay"
            style="width:100%"
            @click="handleSubmit"
          >{{ submitButtonText }}</el-button>

          <!-- 进度条 -->
          <div v-if="currentTaskId && liveProgress[currentTaskId]" class="bt-progress">
            <el-progress
              :percentage="liveProgress[currentTaskId].progress"
              :stroke-width="10"
              :color="liveProgress[currentTaskId].progress >= 100 ? '#67c23a' : '#4D6BFE'"
            />
            <div class="bt-progress-meta">
              {{ liveProgress[currentTaskId].processed }}/{{ liveProgress[currentTaskId].total }}
              <span v-if="liveProgress[currentTaskId].estimatedRemainingSeconds !== undefined">
                · 剩余约{{ formatRemaining(liveProgress[currentTaskId].estimatedRemainingSeconds) }}
              </span>
            </div>
          </div>

          <!-- 实时日志面板 -->
          <div class="bt-log" ref="btLogRef">
            <div v-if="btLogs.length === 0" class="bt-log-empty">暂无日志</div>
            <div
              v-for="(log, idx) in btLogs"
              :key="idx"
              class="bt-log-line"
              :class="`log-${log.step.toLowerCase()}`"
            ><span class="log-ts">[{{ log.ts }}]</span><span class="log-step">[{{ log.step }}]</span>{{ log.msg }}</div>
          </div>
        </div>

        <!-- 右栏：指标 + 曲线 + 图表 + 信号 -->
        <div class="bt-right">
          <!-- 指标卡 -->
          <BacktestMetricsGrid v-if="parsedMetrics" :canonical="canonicalMetrics" :raw="parsedMetrics" />

          <!-- 净值曲线 -->
          <div v-if="currentTaskId && liveEquityMap[currentTaskId]" class="chart-wrapper">
            <div class="realtime-label">
              <span class="signal-pulse" />
              实时净值（推送中）
            </div>
            <v-chart :option="drawerEquityChartOption" autoresize style="width:100%;height:300px" />
          </div>
          <div v-else-if="equityChartData.length" class="chart-wrapper">
            <v-chart :option="equityChartOption" autoresize style="width:100%;height:300px" />
          </div>

          <!-- 可视化分析 4 图 -->
          <BacktestCharts
            v-if="equityChartData.length"
            :equity-data="equityChartData"
            :signals="displaySignalRows"
            :metrics="parsedMetrics"
          />

          <!-- 信号表 -->
          <div v-if="displaySignalRows.length" class="signal-table">
            <SignalTable :rows="displaySignalRows.slice(-50).reverse()" />
          </div>
        </div>
      </div>
    </el-drawer>

    <!-- 详情对话框 -->
    <el-dialog v-model="detailVisible" title="回测详情" width="900px" @closed="activeDetailTab = 'summary'">
      <el-alert
        v-if="detailFallbackError"
        type="warning"
        :closable="false"
        show-icon
        style="margin-bottom:12px"
        :title="`回测详情最新数据加载失败，当前展示列表摘要：${detailFallbackError}`"
      >
        <el-button size="small" @click="handleView(detail)">重试</el-button>
      </el-alert>
      <el-tabs v-model="activeDetailTab">
        <!-- 绩效总览 -->
        <el-tab-pane label="绩效总览" name="summary">
          <el-descriptions :column="2" border style="margin-bottom:20px">
            <el-descriptions-item label="任务ID">{{ detail.taskId }}</el-descriptions-item>
            <el-descriptions-item label="策略ID">{{ detail.strategyId }}</el-descriptions-item>
            <el-descriptions-item label="策略版本">{{ detail.strategyVersion }}</el-descriptions-item>
            <el-descriptions-item label="状态">
              <StatusTag :status="detail.status" :map="BACKTEST_STATUS_MAP" />
            </el-descriptions-item>
            <el-descriptions-item label="开始日期">{{ detail.startDate }}</el-descriptions-item>
            <el-descriptions-item label="结束日期">{{ detail.endDate }}</el-descriptions-item>
            <el-descriptions-item label="初始资金">¥{{ formatNumber(detail.initialCapital) }}</el-descriptions-item>
            <el-descriptions-item label="完成时间">{{ detail.finishAt }}</el-descriptions-item>
            <el-descriptions-item v-if="detail.failReason" label="失败原因" :span="2">
              <span class="text-danger">{{ detail.failReason }}</span>
            </el-descriptions-item>
          </el-descriptions>

          <!-- KPI 指标卡（解析 resultMetrics JSON） -->
          <BacktestMetricsGrid v-if="parsedMetrics" :canonical="canonicalMetrics" :raw="parsedMetrics" />
          <ResultFields v-else-if="detail.resultMetrics" :data="parsedMetrics" empty-text="绩效指标暂不可用" />
          <StateBlock v-else type="empty" title="暂无绩效数据" />
        </el-tab-pane>

        <!-- 净值曲线 -->
        <el-tab-pane label="净值曲线" name="equity">
          <!-- RUNNING 时显示实时净值（边回测边画线） -->
          <div v-if="detail.taskId && liveEquityMap[detail.taskId!]" class="chart-wrapper">
            <div class="realtime-label">
              <span class="signal-pulse" />
              实时净值（推送中）
            </div>
            <v-chart :option="detailEquityChartOption" autoresize style="width:100%;height:340px" />
          </div>
          <div v-else-if="equityChartData.length" class="chart-wrapper">
            <v-chart :option="equityChartOption" autoresize style="width:100%;height:340px" />
          </div>
          <StateBlock v-if="equityError" type="error" :title="`净值数据加载失败：${equityError}`">
            <el-button type="primary" size="small" @click="loadDetailData(detail.taskId!)">重试</el-button>
          </StateBlock>
          <StateBlock v-else-if="!equityLoading" type="empty" title="暂无净值数据" />
          <div v-else class="chart-loading">
            <el-icon aria-hidden="true" class="is-loading"><Loading /></el-icon> 加载中...
          </div>
        </el-tab-pane>

        <!-- 可视化分析（净值+回撤双轴 / 月度收益热力图 / 风险雷达图 / 交易散点图） -->
        <el-tab-pane label="可视化分析" name="charts">
          <BacktestCharts
            :equity-data="equityChartData"
            :signals="displaySignalRows"
            :metrics="parsedMetrics"
          />
        </el-tab-pane>

        <!-- 成本与收益：三系列毛利/费用/净利 + 费用结构（云端无逐笔明细时自动降级说明口径） -->
        <el-tab-pane label="成本与收益" name="costs">
          <BacktestAnalytics
            :equity="equityChartData"
            :initial-cash="detailInitialCash"
            :final-value="detailFinalValue"
            :raw-cost-stats="detailCostStats"
            :commission-rate="detailCommissionRate"
          />
        </el-tab-pane>

        <!-- 信号日志 -->
        <el-tab-pane label="信号日志" name="signals">
          <!-- RUNNING 时显示实时信号（追加展示） -->
          <div v-if="detail.taskId && liveSignalRows[detail.taskId!]?.length" class="realtime-signal-tip">
            <span class="signal-pulse" />
            已收到 {{ liveSignalRows[detail.taskId!].length }} 条实时信号（推送中）
            <el-button link type="primary" size="small" @click="scrollToSignalBottom">跳转最新</el-button>
          </div>
          <div v-if="signalRows.length" class="signal-table" :ref="el => signalTableRef = el as any">
            <SignalTable :rows="displaySignalRows" :max-height="400" />
          </div>
          <StateBlock v-if="signalsError" type="error" :title="`信号数据加载失败：${signalsError}`">
            <el-button type="primary" size="small" @click="loadDetailData(detail.taskId!)">重试</el-button>
          </StateBlock>
          <StateBlock v-else-if="!signalLoading" type="empty" title="暂无信号数据" />
          <div v-else class="chart-loading">
            <el-icon aria-hidden="true" class="is-loading"><Loading /></el-icon> 加载中...
          </div>
        </el-tab-pane>

        <!-- 原始数据 -->
        <el-tab-pane label="原始数据" name="raw">
          <ResultFields :data="parsedMetrics" empty-text="暂无原始绩效数据" />
        </el-tab-pane>
      </el-tabs>
    </el-dialog>

    <BacktestSweepDrawer v-model="sweepVisible" :strategy-options="strategyOptions" />

    <!-- 信号/净值 JSON 旧入口 -->
    <el-dialog v-model="jsonVisible" :title="jsonTitle" width="700px">
      <ResultFields :data="jsonData" empty-text="暂无记录" />
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted, shallowReactive, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, type FormInstance } from 'element-plus'
import { Plus, Refresh, Loading, VideoPlay, DataAnalysis } from '@element-plus/icons-vue'
import '@/config/echarts'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, LegendComponent, MarkLineComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { use } from 'echarts/core'
import VChart from 'vue-echarts'
import {
  getBacktestList, getBacktest, submitBacktest, getBacktestSignals, getBacktestEquity,
  getStrategyList, llmAssistedBacktest, type QuantBacktestTask, type QuantStrategy
} from '@/api/modules/quant'
import { useQuantStream } from '@/composables/useQuantStream'
import type { BacktestProgressPayload, BacktestSignalPayload } from '@/types/quant-stream'
import StateBlock from '@/components/common/StateBlock.vue'
import BreadcrumbNav from '@/components/business/BreadcrumbNav.vue'
import ResultFields from '@/components/business/ResultFields.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import TablePrefsControl from '@/components/business/TablePrefsControl.vue'
import { useTablePrefs } from '@/composables/useTablePrefs'
import type { Tone } from '@/utils/personal-workbench'
import { fromCloudBacktestMetrics } from '@/utils/backtestMetrics'
import { unwrapApi } from '@/utils/api-response'
import BacktestCharts from './BacktestCharts.vue'
import BacktestMetricsGrid from './components/BacktestMetricsGrid.vue'
import BacktestSweepDrawer from './components/BacktestSweepDrawer.vue'
import SignalTable from './components/SignalTable.vue'
import BacktestAnalytics from '@/components/quant/BacktestAnalytics.vue'
import { useTray } from '@/composables/useTray'

use([LineChart, GridComponent, TooltipComponent, LegendComponent, MarkLineComponent, CanvasRenderer])

const { sendNotification } = useTray()

// ==================== SSE 实时流 ====================
const stream = useQuantStream({
  autoConnect: true,
  onConnected: () => {

  }
})

// SSE 状态显示
const streamStatusText = computed(() => {
  const map: Record<string, string> = {
    idle: '流未连接', connecting: '连接中...', connected: '实时流已连接',
    reconnecting: '断线重连', error: '连接异常', closed: '流已关闭'
  }
  return map[stream.status.value] ?? '未知'
})
const streamStatusClass = computed(() => {
  const map: Record<string, string> = {
    idle: 'dot-idle', connecting: 'dot-connecting', connected: 'dot-connected',
    reconnecting: 'dot-reconnecting', error: 'dot-error', closed: 'dot-closed'
  }
  return map[stream.status.value] ?? 'dot-idle'
})

// 实时进度：taskId → 进度对象
const liveProgress = shallowReactive<Record<number, BacktestProgressPayload>>({})
// 实时信号计数：taskId → count
const liveSignalCount = shallowReactive<Record<number, number>>({})
// 实时信号行（追加）：taskId → rows
const liveSignalRows = shallowReactive<Record<number, BacktestSignalPayload[]>>({})
// 实时净值序列（追加）：taskId → equity points
const liveEquityMap = shallowReactive<Record<number, { date: string; equity: number; nav?: number; benchmark?: number | null }[]>>({})
// 表格中最终信号计数（已完成的回测，显示历史总数）
const signalCounts = reactive<Record<number, number>>({})

// 订阅所有表格中 RUNNING 任务的 SSE
const liveTaskIds = new Set<number>()

function subscribeTask(taskId: number) {
  if (liveTaskIds.has(taskId)) return
  liveTaskIds.add(taskId)

  stream.subscribeProgress(taskId, (p) => {
    liveProgress[taskId] = p
    const row = tableData.value.find(t => t.taskId === taskId)
    if (row) row.status = p.status
    if (currentTaskId.value === taskId) {
      btLog('RUN', `进度 ${p.progress}% (${p.processed}/${p.total})`)
    }
  })
  stream.subscribeSignal(taskId, (s) => {
    liveSignalCount[taskId] = (liveSignalCount[taskId] ?? 0) + 1
    if (!liveSignalRows[taskId]) liveSignalRows[taskId] = []
    liveSignalRows[taskId].push(s)
    if (currentTaskId.value === taskId && liveSignalCount[taskId] <= 20) {
      btLog('SIGNAL', `${s.action} ${s.symbol} @${s.price?.toFixed(2)}`)
    }
    if (detail.value.taskId === taskId) {
      signalRows.value = [...signalRows.value, {
        date: new Date(s.ts).toISOString().slice(0, 10),
        symbol: s.symbol,
        action: s.action,
        price: s.price,
        quantity: s.quantity,
        reason: s.reason
      }]
    }
  })
  stream.subscribeComplete(taskId, (c) => {
    delete liveProgress[taskId]
    delete liveSignalCount[taskId]
    stopPollingFallback(taskId)
    const row = tableData.value.find(t => t.taskId === taskId)
    if (row) {
      row.status = c.status
      row.finishAt = c.finishAt ?? new Date().toISOString()
      row.resultMetrics = c.metricsJson
      row.failReason = c.failReason
    }
    signalCounts[taskId] = liveSignalRows[taskId]?.length ?? 0
    if (currentTaskId.value === taskId) {
      btLog(c.status === 'DONE' ? 'DONE' : 'FAIL', `任务 ${taskId} ${c.status === 'DONE' ? '完成' : '失败'}`)
      if (c.status === 'DONE') {
        // 加载结果到右栏
        detail.value = { ...detail.value, taskId, resultMetrics: c.metricsJson, status: c.status }
        loadDetailData(taskId)
      }
    }
    ElMessage.success(`回测任务 ${taskId} 已${c.status === 'DONE' ? '完成' : '失败'}`)
    sendNotification('回测提醒', `任务 ${taskId} 已${c.status === 'DONE' ? '完成' : '失败'}`).catch(() => {})
  })
}

// ── 轮询兜底：SSE 断链（网关/代理缓冲、连接失败等）时仍能拿到回测结果并渲染图表 ──
const pollTimers = new Map<number, ReturnType<typeof setInterval>>()
const POLL_INTERVAL_MS = 3000
const POLL_MAX_DURATION_MS = 10 * 60 * 1000

function startPollingFallback(taskId: number) {
  if (pollTimers.has(taskId)) return
  const startedAt = Date.now()
  const timer = setInterval(async () => {
    if (Date.now() - startedAt > POLL_MAX_DURATION_MS) {
      stopPollingFallback(taskId)
      btLog('FAIL', `任务 ${taskId} 轮询超时，请稍后在列表中查看结果`)
      return
    }
    try {
      const res = await getBacktest(taskId)
      const task = res.data?.data || res.data
      if (!task?.status) return
      if (task.status === 'RUNNING' || task.status === 'QUEUED') return
      stopPollingFallback(taskId)
      const row = tableData.value.find(t => t.taskId === taskId)
      if (row) {
        row.status = task.status
        row.finishAt = task.finishAt
        row.resultMetrics = task.resultMetrics
        row.failReason = task.failReason
      }
      if (currentTaskId.value === taskId) {
        if (task.status === 'DONE') {
          btLog('DONE', `任务 ${taskId} 完成`)
          detail.value = { ...detail.value, taskId, resultMetrics: task.resultMetrics, status: task.status }
          loadDetailData(taskId)
        } else {
          btLog('FAIL', `任务 ${taskId} 失败: ${task.failReason || '未知原因'}`)
        }
      }
      loadData()
    } catch { /* 单次轮询失败忽略，下个周期重试 */ }
  }, POLL_INTERVAL_MS)
  pollTimers.set(taskId, timer)
}

function stopPollingFallback(taskId: number) {
  const timer = pollTimers.get(taskId)
  if (timer) {
    clearInterval(timer)
    pollTimers.delete(taskId)
  }
}

onUnmounted(() => {
  pollTimers.forEach(timer => clearInterval(timer))
  pollTimers.clear()
})

function subscribeAllRunningTasks() {
  tableData.value.filter(t => t.status === 'RUNNING').forEach(t => {
    if (t.taskId) subscribeTask(t.taskId)
  })
}

// ==================== 页面状态 ====================

const loading = ref(false)
const tableData = ref<QuantBacktestTask[]>([])
const total = ref(0)

const queryParams = reactive({
  pageNum: 1,
  pageSize: 10,
  strategyId: '' as string | number,
  status: ''
})

const TABLE_COLUMNS = [
  { key: 'strategyId', label: '策略ID' },
  { key: 'strategyVersion', label: '策略版本' },
  { key: 'initialCapital', label: '初始资金' },
  { key: 'signalCount', label: '实时信号' },
  { key: 'finishAt', label: '完成时间' },
]
const { density, hidden, isHidden, toggleHidden, setDensity, saveFilter, filter, reset: resetTablePrefs } = useTablePrefs('quant.backtest')

/** 回测任务状态映射：文案/色阶统一走 StatusTag */
const BACKTEST_STATUS_MAP: Record<string, { text: string; tone: Tone }> = {
  QUEUED: { text: '排队中', tone: 'muted' },
  RUNNING: { text: '运行中', tone: 'warn' },
  DONE: { text: '成功', tone: 'ok' },
  FAILED: { text: '失败', tone: 'error' },
}

function formatNumber(n?: number) {
  return (n || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function formatRemaining(seconds?: number): string {
  if (seconds === undefined || seconds <= 0) return '-'
  if (seconds < 60) return `${seconds}s`
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`
  return `${(seconds / 3600).toFixed(1)}h`
}

async function loadData() {
  loading.value = true
  try {
    const params: Record<string, unknown> = { ...queryParams }
    if (!params.strategyId) delete params.strategyId
    const res = await getBacktestList(params)
    const page = res.data?.data || res.data
    tableData.value = page?.records || []
    total.value = page?.total || 0
    // 订阅所有 RUNNING 任务
    nextTick(() => subscribeAllRunningTasks())
  } catch (e) {
    ElMessage.error('加载回测列表失败')
  } finally {
    loading.value = false
  }
}

function handleQuery() {
  queryParams.pageNum = 1
  saveFilter({ strategyId: queryParams.strategyId || '', status: queryParams.status || '' })
  loadData()
}

function resetQuery() {
  queryParams.strategyId = ''
  queryParams.status = ''
  queryParams.pageNum = 1
  saveFilter({ strategyId: '', status: '' })
  loadData()
}

function handleResetPrefs() {
  resetTablePrefs()
  queryParams.strategyId = ''
  queryParams.status = ''
  queryParams.pageNum = 1
  loadData()
}

// 启动回测
const dialogVisible = ref(false)
const sweepVisible = ref(false)
const submitting = ref(false)
const formRef = ref<FormInstance>()
const form = reactive({
  strategyId: undefined as number | undefined,
  startDate: '',
  endDate: '',
  initialCapital: 1000000,
  commission: 0.0003,
  slippage: 0.0002,
  benchmark: '000300.SH',
  note: '',
  backtestType: 'event' as 'event' | 'vectorized' | 'llm',
  llmPrompt: '',
  llmStrategyName: ''
})

// 当前抽屉中正在跟踪的任务 ID 与实时日志
const currentTaskId = ref<number | undefined>()
const btLogs = ref<{ ts: string; step: string; msg: string }[]>([])
const btLogRef = ref<HTMLElement>()
function btLog(step: string, msg: string) {
  const ts = new Date().toLocaleTimeString('zh-CN', { hour12: false })
  btLogs.value.push({ ts, step, msg })
  if (btLogs.value.length > 100) btLogs.value.shift()
  // 自动滚到底
  nextTick(() => {
    if (btLogRef.value) btLogRef.value.scrollTop = btLogRef.value.scrollHeight
  })
}
const submitButtonText = computed(() => {
  if (submitting.value) return '排队中...'
  if (currentTaskId.value && liveProgress[currentTaskId.value]) return '执行中...'
  return '启动回测'
})

// 策略下拉选项
const strategyOptions = ref<QuantStrategy[]>([])
const strategyOptionsError = ref('')
const detailFallbackError = ref('')
const equityError = ref('')
const signalsError = ref('')
function errTextOf(e: unknown, fallback: string) {
  return e instanceof Error && e.message ? e.message : fallback
}
async function loadStrategyOptions() {
  strategyOptionsError.value = ''
  try {
    const res = await getStrategyList({ pageNum: 1, pageSize: 1000 })
    const page = res.data?.data || res.data
    strategyOptions.value = page?.records || []
  } catch (e: unknown) {
    strategyOptions.value = []
    strategyOptionsError.value = errTextOf(e, '未知错误')
  }
}

function openSweep() {
  if (strategyOptions.value.length === 0) loadStrategyOptions()
  sweepVisible.value = true
}

function handleAdd() {
  form.strategyId = undefined
  form.startDate = ''
  form.endDate = ''
  form.initialCapital = 1000000
  form.commission = 0.0003
  form.slippage = 0.0002
  form.benchmark = '000300.SH'
  form.note = ''
  currentTaskId.value = undefined
  btLogs.value = []
  equityChartData.value = []
  signalRows.value = []
  if (strategyOptions.value.length === 0) loadStrategyOptions()
  dialogVisible.value = true
}

async function handleSubmit() {
  await formRef.value?.validate()
  submitting.value = true
  btLogs.value = []

  if (form.backtestType === 'llm') {
    btLog('SUBMIT', `LLM 辅助回测: ${form.llmPrompt}`)
    try {
      const res = await llmAssistedBacktest({
        prompt: form.llmPrompt,
        suggestedStrategyName: form.llmStrategyName,
        startDate: form.startDate,
        endDate: form.endDate,
        initialCapital: form.initialCapital,
        benchmark: form.benchmark,
      })
      const result = res?.data?.data
      if (result?.success) {
        btLog('LLM', `策略生成成功: ${result.strategyName}`)
        if (result.groundingDetails) {
          for (const d of result.groundingDetails) btLog('GROUND', d)
        }
        if (result.backtestTaskId) {
          currentTaskId.value = result.backtestTaskId
          btLog('DONE', `回测任务 ${result.backtestTaskId} 已完成`)
          loadData()
        }
        if (result.metrics) {
          btLog('METRICS', `总收益: ${(result.metrics.totalReturn * 100).toFixed(2)}% | 夏普: ${result.metrics.sharpe?.toFixed(2)} | 回撤: ${(result.metrics.maxDrawdown * 100).toFixed(2)}%`)
        }
        ElMessage.success('LLM 辅助回测完成')
      } else {
        btLog('FAIL', result?.error || 'LLM 回测失败')
        ElMessage.error(result?.error || 'LLM 回测失败')
      }
    } catch (e: unknown) {
      btLog('FAIL', e instanceof Error ? e.message : 'LLM 回测提交失败')
      ElMessage.error(e instanceof Error ? e.message : 'LLM 回测提交失败')
    } finally {
      submitting.value = false
    }
    return
  }

  btLog('SUBMIT', `提交回测: 策略${form.strategyId}, ${form.startDate}~${form.endDate}, 基准${form.benchmark || '默认'}`)
  try {
    // 只发后端 BacktestReq 认识的字段，避免把 UI 私有字段（backtestType/llmPrompt/note）混进契约
    const payload = {
      strategyId: Number(form.strategyId),
      startDate: form.startDate,
      endDate: form.endDate,
      initialCapital: form.initialCapital,
      commission: form.commission,
      slippage: form.slippage,
      benchmark: form.benchmark
    }
    const res = await submitBacktest(payload)
    const newTaskId = res?.data?.data?.taskId ?? res?.data?.data
    if (newTaskId) {
      currentTaskId.value = newTaskId
      btLog('QUEUE', `任务 ${newTaskId} 已提交`)
      subscribeTask(newTaskId)
      startPollingFallback(newTaskId)
      loadData()
    } else {
      btLog('FAIL', '提交返回未包含 taskId')
    }
  } catch (e: unknown) {
    btLog('FAIL', e instanceof Error ? e.message : '提交失败')
    ElMessage.error(e instanceof Error ? e.message : '提交失败')
  } finally {
    submitting.value = false
  }
}

// ── 详情页签与数据 ──────────────────────────────────────────────────────
const detailVisible = ref(false)
const activeDetailTab = ref('summary')
const detail = ref<QuantBacktestTask>({})

const parsedMetrics = computed(() => {
  if (!detail.value.resultMetrics) return null
  try {
    return typeof detail.value.resultMetrics === 'string'
      ? JSON.parse(detail.value.resultMetrics)
      : detail.value.resultMetrics
  } catch { return null }
})

/** 成本与收益 tab 的输入：云端任务一般只回指标 + 净值，没有逐笔成交明细 */
const detailCostStats = computed<Record<string, unknown> | null>(() => {
  const m = parsedMetrics.value as Record<string, unknown> | null
  const raw = m?.cost_stats ?? m?.costStats
  return (raw && typeof raw === 'object') ? (raw as Record<string, unknown>) : null
})
const detailInitialCash = computed<number | null>(() => {
  const v = Number(detail.value.initialCapital ?? form.initialCapital ?? 0)
  return Number.isFinite(v) && v > 0 ? v : null
})
const detailFinalValue = computed<number | null>(() => {
  const last = equityChartData.value[equityChartData.value.length - 1]
  const v = Number(last?.equity ?? NaN)
  return Number.isFinite(v) ? v : null
})
const detailCommissionRate = computed<number | null>(() => {
  const v = Number(form.commission)
  return Number.isFinite(v) && v > 0 ? v : null
})

/**
 * 统一口径（P0-3）：云端 resultMetrics 是比率，页面此前到处 `* 100`。
 * 现在只在这里换算成百分数，模板直接读 `*Pct` 字段，杜绝"页面里再乘一次"。
 */
const canonicalMetrics = computed(() => fromCloudBacktestMetrics(detail.value.resultMetrics))

/** 静态净值曲线数据 */
const equityChartData = ref<{ date: string; equity: number; nav?: number; benchmark?: number | null }[]>([])
const equityLoading = ref(false)

/**
 * 把策略净值与基准净值都归一到「起点 = 1」，两者才在同一量纲上。
 * - 优先用后端给的 nav（已是 1 起点）；老记录只有 equity 时按首个非零值折算
 * - benchmark 有些记录叫 benchmark_nav，统一成 benchmark；同样按首个非零值折算
 */
function normalizeEquityPoints(points: { date: string; equity: number; nav?: number; benchmark?: number | null }[]) {
  const stratBase = points
    .map(d => (d.nav != null ? Number(d.nav) : Number(d.equity)))
    .find(v => Number.isFinite(v) && v !== 0)
  const benchBase = points
    .map(d => (d.benchmark != null ? Number(d.benchmark) : NaN))
    .find(v => Number.isFinite(v) && v !== 0)
  return points.map(d => {
    const s = d.nav != null ? Number(d.nav) : Number(d.equity)
    const b = d.benchmark != null ? Number(d.benchmark) : null
    return {
      date: d.date,
      strategyNav: stratBase && Number.isFinite(s) ? s / stratBase : null,
      benchmarkNav: benchBase && b != null && Number.isFinite(b) ? b / benchBase : null
    }
  })
}

function buildEquityChartOption(
  points: { date: string; equity: number; nav?: number; benchmark?: number | null }[],
  seriesName: string,
  color: string
) {
  const data = normalizeEquityPoints(points)
  const hasBenchmark = data.some(d => d.benchmarkNav != null)
  return {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      formatter: (params: any[]) => {
        let html = `${params[0].name}<br/>`
        let strategy: number | null = null
        let benchmark: number | null = null
        params.forEach(p => {
          if (p.value != null) {
            const val = Number(p.value)
            if (p.seriesName === '基准净值') benchmark = val
            else strategy = val
            html += `<span style="color:${p.color}">●</span> ${p.seriesName}: ${val.toFixed(4)}<br/>`
          }
        })
        if (strategy != null && benchmark != null) {
          html += `超额收益: ${((strategy - benchmark) * 100).toFixed(2)}%<br/>`
        }
        return html
      }
    },
    legend: hasBenchmark ? { top: 0, textStyle: { color: '#909399', fontSize: 12 }, itemWidth: 14, data: [seriesName, '基准净值'] } : undefined,
    grid: { top: hasBenchmark ? 36 : 16, right: 24, bottom: 32, left: 56, containLabel: false },
    xAxis: { type: 'category', data: data.map(d => d.date), boundaryGap: false, axisLine: { lineStyle: { color: '#E4E7ED' } }, axisLabel: { fontSize: 11, color: '#909399' } },
    yAxis: { type: 'value', scale: true, splitLine: { lineStyle: { color: '#F5F7FA', type: 'dashed' } }, axisLabel: { fontSize: 11, color: '#909399' } },
    series: [
      {
        name: seriesName, type: 'line', data: data.map(d => d.strategyNav), smooth: true, lineStyle: { width: 2, color }, itemStyle: { color },
        areaStyle: {
          color: {
            type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
            colorStops: color === '#67c23a'
              ? [{ offset: 0, color: 'rgba(103,194,58,0.18)' }, { offset: 1, color: 'rgba(103,194,58,0.01)' }]
              : [{ offset: 0, color: 'rgba(77,107,254,0.18)' }, { offset: 1, color: 'rgba(77,107,254,0.01)' }]
          }
        },
        ...(color === '#4D6BFE' ? { markLine: { silent: true, lineStyle: { color: '#67c23a', type: 'dashed' }, data: [{ type: 'average', name: '均值' }] } } : {})
      },
      ...(hasBenchmark ? [{
        name: '基准净值', type: 'line', data: data.map(d => d.benchmarkNav), smooth: true, showSymbol: false,
        lineStyle: { width: 1.5, type: 'dashed', color: '#E6A23C' }, itemStyle: { color: '#E6A23C' }
      }] : [])
    ]
  }
}

const equityChartOption = computed(() => buildEquityChartOption(equityChartData.value, '策略净值', '#4D6BFE'))

/** 详情页实时净值图表（RUNNING 时追加绘制） */
const detailEquityChartOption = computed(() => {
  const liveData = detail.value.taskId ? liveEquityMap[detail.value.taskId] : []
  return buildEquityChartOption([...equityChartData.value, ...liveData], '实时净值', '#67c23a')
})

/** 抽屉右栏实时净值图表（用 currentTaskId 代替 detail.taskId） */
const drawerEquityChartOption = computed(() => {
  const tid = currentTaskId.value
  const liveData = tid ? liveEquityMap[tid] : []
  return buildEquityChartOption([...equityChartData.value, ...liveData], '实时净值', '#67c23a')
})

/** 信号表格（静态数据 + 实时追加） */
const signalRows = ref<any[]>([])
const signalLoading = ref(false)
const signalTableRef = ref<HTMLElement>()

/** 详情页展示的信号行 = 历史信号 + 实时信号 */
const displaySignalRows = computed(() => {
  const live = detail.value.taskId ? (liveSignalRows[detail.value.taskId] ?? []) : []
  return [...signalRows.value, ...live.map(s => ({
    date: new Date(s.ts).toISOString().slice(0, 10),
    symbol: s.symbol,
    action: s.action,
    price: s.price,
    quantity: s.quantity,
    reason: s.reason
  }))]
})

function scrollToSignalBottom() {
  nextTick(() => {
    const el = (signalTableRef.value as any)?.$el ?? signalTableRef.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

async function loadDetailData(taskId: number) {
  equityLoading.value = true
  signalLoading.value = true
  equityError.value = ''
  signalsError.value = ''
  equityChartData.value = []
  signalRows.value = []

  const [eqRes, sigRes] = await Promise.allSettled([
    getBacktestEquity(taskId),
    getBacktestSignals(taskId)
  ])

  if (eqRes.status === 'rejected') {
    equityError.value = errTextOf(eqRes.reason, '未知错误')
  } else if (eqRes.status === 'fulfilled') {
    const raw = unwrapApi<unknown>(eqRes.value)
    if (Array.isArray(raw)) {
      equityChartData.value = raw.map((item: Record<string, unknown>) => ({
        date: String(item.date ?? item.time ?? item.x ?? ''),
        equity: Number(item.equity ?? item.value ?? 1),
        nav: item.nav != null ? Number(item.nav) : undefined,
        benchmark: item.benchmark != null ? Number(item.benchmark) : (item.benchmark_nav != null ? Number(item.benchmark_nav) : null)
      }))
    } else if (raw && typeof raw === 'object') {
      const obj = raw as Record<string, unknown>
      const keys = Object.keys(obj)
      const firstKey = keys.find(k => k !== 'dates')
      if (firstKey && Array.isArray(obj[firstKey])) {
        equityChartData.value = (obj[firstKey] as number[]).map((v, i) => ({ date: (obj.dates as string[])?.[i] ?? i.toString(), equity: v }))
      }
    }
  }
  equityLoading.value = false

  if (sigRes.status === 'rejected') {
    signalsError.value = errTextOf(sigRes.reason, '未知错误')
  } else if (sigRes.status === 'fulfilled') {
    const raw = unwrapApi<unknown>(sigRes.value)
    if (Array.isArray(raw)) {
      signalRows.value = raw.map((item: Record<string, unknown>) => ({ date: item.date ?? item.time ?? '', symbol: item.symbol ?? item.code ?? '-', action: item.action ?? item.signal ?? '-', price: item.price ?? item.value, quantity: item.quantity ?? item.amount ?? '-', reason: item.reason ?? item.note ?? '' }))
      signalCounts[taskId] = raw.length
    }
  }
  signalLoading.value = false
}

async function handleView(row: QuantBacktestTask) {
  detailFallbackError.value = ''
  try {
    const res = await getBacktest(row.taskId!)
    detail.value = res.data?.data || res.data || row
  } catch (e: unknown) {
    detail.value = row
    detailFallbackError.value = errTextOf(e, '未知错误')
  }
  activeDetailTab.value = 'summary'
  detailVisible.value = true
  if (row.taskId) {
    loadDetailData(row.taskId)
    if (row.status === 'RUNNING') subscribeTask(row.taskId)
  }
}

// 信号/净值旧入口
const jsonVisible = ref(false)
const jsonTitle = ref('')
const jsonData = ref<Record<string, any> | null>(null)

function toRecord(data: unknown): Record<string, any> {
  return Array.isArray(data) ? { 记录数: data.length, 明细: data } : (data as Record<string, any>)
}

async function handleSignals(row: QuantBacktestTask) {
  try {
    const res = await getBacktestSignals(row.taskId!)
    jsonTitle.value = '信号日志'
    jsonData.value = toRecord(res.data?.data ?? res.data ?? [])
    jsonVisible.value = true
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '获取信号失败') }
}

async function handleEquity(row: QuantBacktestTask) {
  try {
    const res = await getBacktestEquity(row.taskId!)
    jsonTitle.value = '净值曲线'
    jsonData.value = toRecord(res.data?.data ?? res.data ?? [])
    jsonVisible.value = true
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '获取净值失败') }
}

const route = useRoute()

onMounted(async () => {
  if (typeof filter.value.strategyId === 'string' || typeof filter.value.strategyId === 'number') {
    queryParams.strategyId = filter.value.strategyId
  }
  if (typeof filter.value.status === 'string') queryParams.status = filter.value.status
  await loadData()
  await loadStrategyOptions()
  // B3-6 实体深链：命令面板带 taskId 进入时直开回测详情
  const taskId = Number(route.query.taskId)
  if (Number.isFinite(taskId) && taskId > 0) {
    const hit = tableData.value.find((row) => Number(row.taskId) === taskId)
    await handleView(hit || ({ taskId } as QuantBacktestTask))
  }
  // 从策略管理页跳转带 strategyId query 时，预填并打开启动回测对话框
  const sid = route.query.strategyId
  if (sid !== undefined && sid !== null && sid !== '') {
    form.strategyId = Number(sid)
    form.startDate = ''
    form.endDate = ''
    form.initialCapital = 1000000
    form.commission = 0.0003
    form.slippage = 0.0002
    form.benchmark = '000300.SH'
    form.note = ''
    currentTaskId.value = undefined
    btLogs.value = []
    dialogVisible.value = true
  }
})
</script>

<style scoped>
/* ── SSE 连接状态指示器 ──────────────────────── */
.stream-status-bar {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
  padding: 0 8px;
}

.stream-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.dot-idle      { background: var(--el-text-color-disabled); }
.dot-connecting { background: var(--el-color-warning); animation: pulse 1s infinite; }
.dot-connected { background: var(--el-color-success); }
.dot-reconnecting { background: var(--el-color-warning); animation: pulse 1.5s infinite; }
.dot-error     { background: var(--el-color-danger); }
.dot-closed    { background: var(--el-text-color-disabled); }

@keyframes pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.5; transform: scale(0.85); }
}

/* ── 实时进度条 ──────────────────────────────── */
.inline-progress {
  margin-top: 4px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.progress-label {
  font-size: var(--kk-font-size-2xs);
  color: var(--el-text-color-secondary);
  text-align: left;
}

.time-estimate {
  color: var(--kk-brand);
}

/* ── 实时信号计数 ────────────────────────────── */
.live-signal-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  background: var(--kk-success-bg);
  border: 1px solid var(--kk-success);
  color: var(--el-color-success);
  border-radius: var(--kk-radius-card-sm);
  padding: 1px 6px;
  font-size: var(--kk-font-size-xs);
  font-weight: 600;
}

.signal-pulse {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--el-color-success);
  animation: blink 1.2s ease-in-out infinite;
  flex-shrink: 0;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.3; }
}

.signal-count-zero {
  color: var(--el-text-color-disabled);
  font-size: var(--kk-font-size-sm);
}

/* ── 实时净值标签 ────────────────────────────── */
.realtime-label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-color-success);
  margin-bottom: 8px;
}

/* ── 实时信号提示 ────────────────────────────── */
.realtime-signal-tip {
  display: flex;
  align-items: center;
  gap: 6px;
  background: var(--kk-success-bg);
  border: 1px solid var(--kk-success);
  border-radius: var(--kk-radius-xs);
  padding: 6px 12px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-color-success);
  margin-bottom: 8px;
}

/* ── 通用样式 ────────────────────────────────── */

.chart-wrapper { background: var(--kk-bg-card); border: 1px solid var(--kk-bg-content); border-radius: var(--kk-radius-sm); padding: 12px 8px 4px; }
.chart-loading { text-align: center; color: var(--el-text-color-secondary); padding: 60px 0; font-size: var(--kk-font-size-base); }
.signal-table { border: 1px solid var(--kk-border); border-radius: var(--kk-radius-sm); overflow: hidden; }

/* ── 回测抽屉两栏布局 ── */
.bt-drawer-body {
  display: grid;
  grid-template-columns: 280px 1fr;
  gap: 16px;
  height: 100%;
  padding: 0 4px;
  overflow: hidden;
}
.bt-left {
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow-y: auto;
  padding-right: 4px;
}
.bt-right {
  display: flex;
  flex-direction: column;
  gap: 16px;
  overflow-y: auto;
  padding-right: 8px;
}
.bt-progress { margin-top: 4px; }
.bt-progress-meta { font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); margin-top: 4px; text-align: center; }
.bt-log {
  background: var(--kk-code-bg);
  border-radius: var(--kk-radius-control);
  padding: 10px 12px;
  font-family: 'Consolas', 'Monaco', monospace;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  flex: 1;
  min-height: 200px;
  overflow-y: auto;
  color: var(--kk-code-fg);
}
.bt-log-line { white-space: pre-wrap; word-break: break-all; }
.bt-log-line .log-ts { color: var(--kk-text-secondary); margin-right: 6px; }
.bt-log-line .log-step { font-weight: 600; margin-right: 6px; }
.bt-log-line.log-init .log-step, .bt-log-line.log-submit .log-step { color: var(--kk-brand); }
.bt-log-line.log-run .log-step, .bt-log-line.log-queue .log-step { color: var(--el-color-warning); }
.bt-log-line.log-signal .log-step { color: var(--el-color-success); }
.bt-log-line.log-done .log-step { color: var(--el-color-success); }
.bt-log-line.log-fail .log-step { color: var(--el-color-danger); }
.bt-log-empty { color: var(--kk-text-secondary); text-align: center; padding: 40px 0; }
.text-danger { color: var(--kk-danger); }
</style>
