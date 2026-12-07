<template>
  <div class="runs-page online-runs">
    <div class="head">
      <div>
        <h2>
          策略运行
          <el-tag size="small" effect="plain" type="primary">网页端账号</el-tag>
          <span class="online-badge">服务端数据 · 与网页端一致</span>
        </h2>
        <p class="sub">实盘实例与模拟实例均来自服务端 `/quant`；启动新实例请到网页端同款入口。</p>
      </div>
      <div class="head-actions">
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
        <el-button size="small" @click="go('/quant/instance')">实盘实例</el-button>
        <el-button size="small" type="primary" @click="go('/quant/sim-trading/instance')">模拟实例</el-button>
      </div>
    </div>

    <el-alert
      v-if="errors.length"
      type="warning"
      :closable="false"
      show-icon
      class="note"
      title="部分服务端实例读取失败"
      :description="errors.join('；')"
    />

    <div class="scope-bar">
      <el-radio-group v-model="scope" size="small">
        <el-radio-button value="all">全部</el-radio-button>
        <el-radio-button value="live">实盘</el-radio-button>
        <el-radio-button value="sim">模拟</el-radio-button>
      </el-radio-group>
      <div class="online-chips">
        <span>运行中 <b class="font-numeric">{{ runningCount }}</b></span>
        <span>实盘 <b class="font-numeric">{{ liveCount }}</b></span>
        <span>模拟 <b class="font-numeric">{{ simCount }}</b></span>
      </div>
    </div>

    <el-table v-if="visible.length" :data="visible" size="small" stripe>
      <el-table-column label="策略" min-width="150" show-overflow-tooltip>
        <template #default="{ row }">{{ row.strategyName }}</template>
      </el-table-column>
      <el-table-column label="模式" width="70">
        <template #default="{ row }">
          <el-tag size="small" effect="plain" :type="row.mode === 'live' ? 'danger' : 'success'">
            {{ row.mode === 'live' ? '实盘' : '模拟' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="实例" :min-width="narrow ? 140 : 180" show-overflow-tooltip>
        <template #default="{ row }"><span class="mono">{{ row.instanceId || '—' }}</span></template>
      </el-table-column>
      <el-table-column label="初始资金" :width="narrow ? 112 : 120" align="right">
        <template #default="{ row }"><span class="font-numeric">{{ money(row.capital) }}</span></template>
      </el-table-column>
      <!-- 窄窗口下状态/开始时间会被固定操作列压住，先隐藏（详情弹窗里仍在） -->
      <el-table-column v-if="!narrow" label="状态" width="86">
        <template #default="{ row }">
          <el-tag size="small" effect="plain" :type="statusTagType(row.status)">
            {{ statusLabel(row.status) }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column v-if="!narrow" label="开始时间" width="150" show-overflow-tooltip>
        <template #default="{ row }">{{ row.startedAt?.slice(0, 19) || '—' }}</template>
      </el-table-column>
      <el-table-column label="操作" :width="narrow ? 172 : 188" fixed="right">
        <template #default="{ row }">
          <div class="row-actions">
            <el-button
              v-if="isRunning(asInstance(row))"
              size="small"
              link
              type="warning"
              :loading="busy === row.key"
              @click="onPause(asInstance(row))"
            >暂停</el-button>
            <el-button
              v-if="canResume(asInstance(row))"
              size="small"
              link
              type="primary"
              :loading="busy === row.key"
              @click="onResume(asInstance(row))"
            >启动</el-button>
            <el-button
              v-if="isRunning(asInstance(row)) || isPaused(asInstance(row))"
              size="small"
              link
              type="danger"
              :loading="busy === row.key"
              @click="onStop(asInstance(row))"
            >停止</el-button>
          </div>
        </template>
      </el-table-column>
    </el-table>

    <StateBlock
      v-else-if="loading"
      type="loading"
      title="正在读取服务端实例…"
      description="实例列表来自网页端账号，不需要启动本机引擎。"
    />
    <StateBlock
      v-else
      type="empty"
      title="网页端账号下还没有策略实例"
      description="先到网页端策略页创建并启动实例，桌面端这里会同步显示。"
      action-text="打开实盘实例页"
      action-type="primary"
      @action="go('/quant/instance')"
    />

    <p class="muted">
      在线模式的实例状态以服务端为准；本机引擎的模拟/实盘运行仍可在「切换单机模式」后查看，两套数据不混列。
    </p>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useNarrowViewport } from '@/composables/useNarrowViewport'
import {
  getInstanceList,
  getStrategyList,
  pauseInstance,
  resumeInstance,
  stopInstance,
  type QuantInstance,
  type QuantStrategy,
} from '@/api/modules/quant'
import {
  listInstances,
  pauseInstance as pauseSimInstance,
  resumeInstance as resumeSimInstance,
  startInstance as startSimInstance,
  stopInstance as stopSimInstance,
  type SimInstanceVO,
} from '@/api/modules/quant-sim-trading'
import StateBlock from '@/components/common/StateBlock.vue'
import { rememberStrategyNames, strategyDisplayName } from '@/utils/strategy-name'

const router = useRouter()
/** 窄窗口：列太多会把金额/状态压到固定操作列底下，按宽度收起次要列 */
const narrow = useNarrowViewport()

interface UnifiedInstance {
  key: string
  instanceId: string
  strategyId: number | null
  strategyName: string
  mode: 'live' | 'sim'
  status: string
  capital: number | null
  startedAt: string
  message: string
}

const loading = ref(false)
const errors = ref<string[]>([])
const live = ref<UnifiedInstance[]>([])
const sim = ref<UnifiedInstance[]>([])
const strategies = ref<QuantStrategy[]>([])
const scope = ref<'all' | 'live' | 'sim'>('all')
const busy = ref('')

function asInstance(v: unknown): UnifiedInstance {
  return v as UnifiedInstance
}

function bodyOf(res: unknown): unknown {
  const r = res as { data?: { data?: unknown } } | undefined
  return r?.data?.data ?? r?.data ?? res
}

function listOf(res: unknown): unknown[] {
  const raw = bodyOf(res) as { records?: unknown[]; list?: unknown[] } | unknown[] | undefined
  if (Array.isArray(raw)) return raw
  return raw?.records ?? raw?.list ?? []
}

function num(v: unknown): number | null {
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}

function money(v: unknown): string {
  const n = num(v)
  return n === null ? '—' : n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function norm(v: unknown): string {
  return String(v ?? '').toUpperCase()
}

function statusLabel(v?: string): string {
  const map: Record<string, string> = {
    RUNNING: '运行中', PAUSED: '已暂停', STOPPED: '已停止', ERROR: '异常', INIT: '启动中',
  }
  return map[norm(v)] || v || '—'
}

function statusTagType(v?: string): 'success' | 'warning' | 'info' | 'danger' | 'primary' {
  const s = norm(v)
  if (s === 'RUNNING') return 'success'
  if (s === 'PAUSED') return 'warning'
  if (s === 'ERROR') return 'danger'
  if (s === 'INIT') return 'primary'
  return 'info'
}

function isRunning(r: UnifiedInstance): boolean { return norm(r.status) === 'RUNNING' }
function isPaused(r: UnifiedInstance): boolean { return norm(r.status) === 'PAUSED' }
function canResume(r: UnifiedInstance): boolean { return ['INIT', 'STOPPED', 'ERROR'].includes(norm(r.status)) }

const all = computed(() => [...live.value, ...sim.value])
const visible = computed(() => scope.value === 'all' ? all.value : all.value.filter((r) => r.mode === scope.value))
const runningCount = computed(() => all.value.filter(isRunning).length)
const liveCount = computed(() => live.value.length)
const simCount = computed(() => sim.value.length)

function mapNames(): void {
  const nameById = new Map<number, string>()
  for (const s of strategies.value) {
    if (s.strategyId != null) nameById.set(Number(s.strategyId), s.strategyName || '')
  }
  for (const list of [live.value, sim.value]) {
    for (const r of list) {
      const fromList = r.strategyId == null ? '' : nameById.get(Number(r.strategyId)) || ''
      r.strategyName = strategyDisplayName(r.strategyId, fromList || r.strategyName, '不在策略库')
    }
  }
}

async function loadStrategies(): Promise<void> {
  try {
    strategies.value = listOf(await getStrategyList({ pageNum: 1, pageSize: 100 })) as QuantStrategy[]
    rememberStrategyNames(strategies.value)
    mapNames()
  } catch (e) {
    errors.value.push(`策略读取失败：${String((e as Error)?.message || e)}`)
  }
}

async function load(): Promise<void> {
  loading.value = true
  errors.value = []
  // 策略名只用于展示，不阻塞实例列表
  void loadStrategies()
  const [liveRes, simRes] = await Promise.allSettled([
    getInstanceList({ pageSize: 100 }),
    listInstances({ pageNum: 1, pageSize: 100 }),
  ])

  if (liveRes.status === 'fulfilled') {
    live.value = (listOf(liveRes.value) as QuantInstance[]).map((it) => ({
      key: `live:${it.instanceId || it.strategyId}`,
      instanceId: it.instanceId || '',
      strategyId: it.strategyId ?? null,
      strategyName: strategyDisplayName(it.strategyId, it.strategyName, '不在策略库'),
      mode: 'live' as const,
      status: norm(it.status),
      capital: num(it.initialCapital),
      startedAt: it.startedAt || it.createTime || '',
      message: it.message || '',
    }))
  } else {
    live.value = []
    errors.value.push(`实盘实例读取失败：${String((liveRes.reason as Error)?.message || liveRes.reason)}`)
  }

  if (simRes.status === 'fulfilled') {
    sim.value = (listOf(simRes.value) as SimInstanceVO[]).map((it) => ({
      key: `sim:${it.instanceId || it.strategyId}`,
      instanceId: it.instanceId || '',
      strategyId: it.strategyId ?? null,
      strategyName: strategyDisplayName(it.strategyId, null, '不在策略库'),
      mode: 'sim' as const,
      status: norm(it.status),
      capital: num(it.initialCapital),
      startedAt: it.startedAt || it.createTime || '',
      message: it.lastErrorMessage || '',
    }))
  } else {
    sim.value = []
    errors.value.push(`模拟实例读取失败：${String((simRes.reason as Error)?.message || simRes.reason)}`)
  }

  mapNames()
  loading.value = false
}

async function runAction(row: UnifiedInstance, action: 'pause' | 'resume' | 'stop'): Promise<void> {
  if (!row.instanceId) {
    ElMessage.error('实例 ID 为空，无法执行操作')
    return
  }
  if (action === 'stop') {
    try {
      await ElMessageBox.confirm(
        `${row.mode === 'live' ? '实盘' : '模拟'}实例「${row.strategyName}」停止后将不再产生信号，确认停止？`,
        '停止实例',
        { type: 'warning', confirmButtonText: '停止', cancelButtonText: '取消' }
      )
    } catch {
      return
    }
  }
  busy.value = row.key
  try {
    if (row.mode === 'live') {
      if (action === 'pause') await pauseInstance(row.instanceId)
      else if (action === 'resume') await resumeInstance(row.instanceId)
      else await stopInstance(row.instanceId)
    } else {
      if (action === 'pause') await pauseSimInstance(row.instanceId)
      else if (action === 'resume') {
        if (norm(row.status) === 'STOPPED') await startSimInstance(row.instanceId)
        else await resumeSimInstance(row.instanceId)
      } else await stopSimInstance(row.instanceId)
    }
    ElMessage.success(action === 'pause' ? '已暂停' : action === 'resume' ? '已启动' : '已停止')
    await load()
  } catch (e) {
    ElMessage.error((e as Error)?.message || '操作失败')
  } finally {
    busy.value = ''
  }
}

function onPause(row: UnifiedInstance): void { void runAction(row, 'pause') }
function onStop(row: UnifiedInstance): void { void runAction(row, 'stop') }
function onResume(row: UnifiedInstance): void {
  // 模拟侧 STOPPED 用 start；其余统一 resume
  const action = row.mode === 'sim' && norm(row.status) === 'STOPPED' ? 'resume' : 'resume'
  void runAction(row, action)
}

function go(path: string): void {
  router.push(path).catch(() => {})
}

onMounted(() => { void load() })
</script>

<style scoped>
.online-runs .online-badge {
  margin-left: 8px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary, #909399);
}
.online-chips {
  display: flex;
  gap: 16px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary, #909399);
}
.online-chips b { color: var(--el-text-color-primary, #303133); margin-left: 2px; }
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: var(--kk-font-size-sm);
}
</style>
