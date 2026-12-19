<script setup lang="ts">
// 个人端「策略开发」：只做策略列表 —— 新增（一句话生成）/ 发布 / 启动运行 / 详情 / 删除。
// 口径与后台「策略管理」一致：草稿（draft）不可运行，发布成"已发布"（verified）后才能启动运行。
// 回测、运行、台账仍在各自页面完成，本页不再堆参数面板与代码编辑器。
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import StateBlock from '@/components/common/StateBlock.vue'
import StrategyDraftCard from './components/StrategyDraftCard.vue'
import StrategyDataReqEditor from './components/StrategyDataReqEditor.vue'
import {
  LocalDraftClarifyError,
  deleteLocalStrategy,
  draftLocalStrategy,
  generateLocalStrategy,
  getLocalStrategyDetail,
  listLocalStrategies,
  rollbackLocalStrategy,
  saveLocalStrategyDraft,
  transitionLocalStrategy,
  unlinkLocalStrategyFromCloud,
  uploadLocalStrategyToCloud,
  type LocalBacktestResult,
  type LocalDraft,
  type LocalStrategy,
  type LocalStrategyBacktestRow,
  type LocalStrategyDetail,
  type LocalStrategyVersion
} from '@/api/modules/local'
import {
  listLibraryStrategies,
  mapSharedToLocalTemplate,
  templateLabel,
  type LibraryStrategy
} from '@/api/modules/strategy-library'
import { getStrategyList, publishStrategy as publishCloudStrategy, type QuantStrategy } from '@/api/modules/quant'
import {
  createInstance as createSimInstance,
  listInstances as listSimInstances,
  startInstance as startSimInstance
} from '@/api/modules/quant-sim-trading'
import { cloudSyncState } from '@/config/dataDomain'
import { cloudLeaseBlockReason } from '@/config/cloudRunGate'
import { getRunLeaseStatus } from '@/api/modules/run-lease'
import { useUserStore } from '@/stores/user'
import { useNarrowViewport } from '@/composables/useNarrowViewport'
import { duplicateNameLabels, onlyDuplicated } from '@/utils/strategy-duplicates'
import { strategyEmptyView } from '@/utils/strategy-list-empty'
import { ONLINE_STRATEGY_NOTE, onlineHeaderSummary } from '@/utils/strategy-page-copy'

// --- 状态口径 ----------------------------------------------------------------
// 引擎侧状态机：draft → verified → simulating → live；stopped 只能回 draft。
// 展示口径按产品说法翻译：草稿=未发布、verified=已发布（唯一可启动运行的状态）。

type TagType = 'info' | 'success' | 'warning' | 'danger'

const STATUS_META: Record<string, { text: string; tag: TagType }> = {
  draft: { text: '草稿（未发布）', tag: 'info' },
  verified: { text: '已发布', tag: 'success' },
  simulating: { text: '模拟运行中', tag: 'warning' },
  live: { text: '实盘运行中', tag: 'danger' },
  stopped: { text: '已停用', tag: 'info' }
}

const STATUS_FILTERS = [
  // 用 'all' 而不是 ''：Element Plus 把空字符串当成"未选择"，会显示英文默认占位 "Select"
  { value: 'all', label: '全部状态' },
  { value: 'draft', label: '草稿（未发布）' },
  { value: 'verified', label: '已发布' },
  { value: 'simulating', label: '模拟运行中' },
  { value: 'live', label: '实盘运行中' },
  { value: 'stopped', label: '已停用' }
]

/** 只有已发布（verified）能启动运行；运行中的状态给"去运行页"，不给重复启动 */
const RUNNING_STATUS = new Set(['simulating', 'live'])

function statusMeta(status?: string): { text: string; tag: TagType } {
  return STATUS_META[status || ''] || { text: status || '未知', tag: 'info' }
}

function canRun(status?: string): boolean {
  return status === 'verified'
}

function isUnpublished(status?: string): boolean {
  return status === 'draft' || status === 'stopped'
}

// --- 列表 --------------------------------------------------------------------

const router = useRouter()
/** 窄窗口：列太多会把中间列压到固定操作列底下，按宽度收起次要列 */
const narrow = useNarrowViewport()
const userStore = useUserStore()
const loading = ref(false)
const strategies = ref<LocalStrategy[]>([])
const keyword = ref('')
const statusFilter = ref('all')
/** 「只看重名」：重名策略散在列表里要靠肉眼找，勾上后只剩有同名的那几份 */
const onlyDuplicate = ref(false)
const lastError = ref('')
const busyId = ref('')
/**
 * B11：次要操作收进「···」。用 el-dropdown 而非自定义浮层：
 * 它会 teleport 到 body 并做边界翻转，避免被表格单元格的 overflow:hidden 裁掉，
 * 同时自带方向键导航、Escape 关闭与 menu/menuitem 语义。
 */
type MoreCommand = 'detail' | 'unpublish' | 'delete' | 'transfer' | 'unlink'
interface MorePayload {
  action: MoreCommand
  row: LocalStrategy
}
function onMoreCommand(payload: MorePayload) {
  const { action, row } = payload
  switch (action) {
    case 'detail':
      openDetail(row)
      break
    case 'unpublish':
      void unpublish(row)
      break
    case 'delete':
      void removeStrategy(row)
      break
    case 'transfer':
      void transferToCloud(row)
      break
    case 'unlink':
      void unlinkFromCloud(row)
      break
  }
}

const filtered = computed(() => {
  const kw = keyword.value.trim()
  const pool = onlyDuplicate.value ? onlyDuplicated(strategies.value) : strategies.value
  return pool.filter((s) => {
    if (statusFilter.value !== 'all' && s.status !== statusFilter.value) return false
    if (kw && !s.name.includes(kw)) return false
    return true
  })
})

/** 生效中的筛选条件（用中文标签，直接进空态文案） */
const activeFilters = computed(() => {
  const out: string[] = []
  const kw = keyword.value.trim()
  if (kw) out.push(`搜索「${kw}」`)
  if (statusFilter.value !== 'all') {
    const label = STATUS_FILTERS.find((s) => s.value === statusFilter.value)?.label
    out.push(`状态：${label ?? statusFilter.value}`)
  }
  if (onlyDuplicate.value) out.push('只看重名')
  return out
})

/** 空表分两种：本机真没有策略 vs 筛选筛空了 */
const emptyView = computed(() => strategyEmptyView(strategies.value.length, activeFilters.value))

function onEmptyAction() {
  if (emptyView.value.action === 'create') {
    openCreate()
    return
  }
  keyword.value = ''
  statusFilter.value = 'all'
  onlyDuplicate.value = false
}

// 「已发布」按"已发布过"算：启动运行后状态会变成 simulating/live，仍属于已发布，
// 否则会出现「已发布 0 份 · 运行中 1 份」这种自相矛盾的口径。
const PUBLISHED_STATUS = new Set(['verified', 'simulating', 'live'])
const publishedCount = computed(() =>
  strategies.value.filter((s) => PUBLISHED_STATUS.has(s.status || '')).length
)
const stoppedCount = computed(() => strategies.value.filter((s) => s.status === 'stopped').length)
/** 已转存云端（含"待更新"）的份数：本机表头上的数据域摘要 */
const linkedCount = computed(() => strategies.value.filter((s) => cloudSyncState(s) !== 'local_only').length)
const runningCount = computed(() => strategies.value.filter((s) => RUNNING_STATUS.has(s.status || '')).length)

/** B7：演示/内置策略打「示例」角标，重名策略提示，避免用户分不清哪份是自己的 */
const DEMO_NAME_RE = /(测试|test|demo|示例|sma|双均线.*导入)/i
function isDemo(row: LocalStrategy): boolean {
  return DEMO_NAME_RE.test(row.name || '') || /demo|test/i.test(row.source || '')
}
const duplicateNames = computed(() => duplicateNameLabels(strategies.value))
const demoCount = computed(() => strategies.value.filter(isDemo).length)

function asStrategy(row: unknown): LocalStrategy {
  return row as LocalStrategy
}

function fmtTime(v?: string): string {
  if (!v) return '—'
  return v.replace('T', ' ').slice(0, 16)
}

/** 标的：策略假设里的 symbol 优先，其次 params.symbol / code；都没有 = 运行时自动选股 */
function symbolOf(row: LocalStrategy): string {
  const params = row.params || {}
  const assumptions = (params.assumptions as Record<string, unknown> | undefined) || {}
  const raw = assumptions.symbol ?? params.symbol ?? params.code
  return raw === undefined || raw === null || raw === '' ? '自动选股' : String(raw)
}

function originOf(row: LocalStrategy): string {
  if ((row.tags || []).includes('local-ai')) return '一句话生成'
  const params = row.params || {}
  const tpl = params.template
  return typeof tpl === 'string' && tpl ? `模板 · ${tpl}` : '—'
}

/**
 * 云端策略（/quant/strategy/list）：在线模式下与网页端「策略管理」同一份数据。
 * 只读展示；编辑/发布/删除统一去网页端，本页不再从本机库取值。
 */
const sharedStrategies = ref<LibraryStrategy[]>([])
const sharedError = ref('')
const sharedLocked = ref(false)
const sharedDetailVisible = ref(false)
const sharedDetail = ref<LibraryStrategy | null>(null)

/** 云端策略 → 列表行（保留原始对象，详情里按真实字段展示） */
function cloudStrategyToRow(s: QuantStrategy): LibraryStrategy {
  const sid = Number(s.strategyId ?? 0)
  return {
    key: `cloud:${sid || s.strategyCode || s.strategyName || 'unknown'}`,
    name: s.strategyName || s.strategyCode || (sid ? `策略 ${sid}` : '未命名策略'),
    status: String(s.status || 'DRAFT'),
    // currentVersion 是 `v...` 字符串，不是数字；版本列单独按原文展示
    version: null,
    createdAt: s.createTime || s.updateTime || '—',
    description: s.description || s.remark || '—',
    origin: 'shared',
    raw: { ...(s as unknown as Record<string, unknown>) }
  }
}

function cloudRows(res: unknown): QuantStrategy[] {
  const r = res as { data?: { data?: unknown; records?: unknown[] } } | undefined
  const body = r?.data?.data ?? r?.data ?? res
  const raw = body as { records?: unknown[]; list?: unknown[] } | unknown[] | undefined
  const rows = Array.isArray(raw) ? raw : raw?.records ?? raw?.list ?? []
  return rows as QuantStrategy[]
}

/** 本机已转存策略的云端 id 集合：用来在云端只读表里认出"这条就是从本机传上去的" */
const localMirrorIds = computed(() => {
  const ids = new Set<string>()
  for (const s of strategies.value) {
    if (s.cloud_id) ids.add(String(s.cloud_id))
  }
  return ids
})

/** 云端行是否就是本机某条策略的副本（同一条策略会同时出现在两张表里，必须标出来） */
function isLocalMirror(row: LibraryStrategy): boolean {
  // 只在在线模式生效：单机模式的第二张表是"共享库"，不是云端副本，id 空间不同
  if (!userStore.isOnline) return false
  const raw = row.raw as Record<string, unknown> | undefined
  const sid = String(raw?.strategyId ?? row.key.replace(/^cloud:/, ''))
  return Boolean(sid) && localMirrorIds.value.has(sid)
}

function sharedVersion(row: LibraryStrategy): string {  const cur = String((row.raw as Record<string, unknown> | undefined)?.currentVersion ?? '').trim()
  if (cur) return cur.startsWith('v') ? cur : `v${cur}`
  return row.version ? `v${row.version}` : '—'
}

const SHARED_STATUS_META: Record<string, { text: string; tag: TagType }> = {
  PUBLISHED: { text: '已发布', tag: 'success' },
  DRAFT: { text: '草稿', tag: 'info' },
  ARCHIVED: { text: '已归档', tag: 'info' }
}

function sharedStatusMeta(status?: string): { text: string; tag: TagType } {
  return SHARED_STATUS_META[(status || '').toUpperCase()] || { text: status || '未知', tag: 'info' }
}

function openSharedDetail(row: LibraryStrategy) {
  sharedDetail.value = row
  sharedDetailVisible.value = true
}

/** el-table 插槽 row 收敛回共享库行类型 */
function asShared(row: unknown): LibraryStrategy {
  return row as LibraryStrategy
}

/** 共享库里真正能核对的原字段（不同后端字段名有出入，按存在与否展示） */
const sharedDetailFields = computed<{ key: string; value: string }[]>(() => {
  const raw = (sharedDetail.value?.raw ?? {}) as Record<string, unknown>
  const keys = ['strategyCode', 'strategy_code', 'pythonClass', 'python_class', 'strategyType', 'market', 'frequency', 'riskLevel', 'status', 'currentVersion', 'createTime', 'remark']
  const rows: { key: string; value: string }[] = []
  for (const k of keys) {
    const v = raw[k]
    if (v === undefined || v === null || v === '') continue
    rows.push({ key: k, value: typeof v === 'object' ? JSON.stringify(v) : String(v) })
  }
  const schema = raw.paramsSchema ?? raw.params_schema
  if (schema !== undefined && schema !== null && schema !== '') {
    rows.push({ key: 'paramsSchema', value: typeof schema === 'object' ? JSON.stringify(schema, null, 2) : String(schema) })
  }
  return rows
})

const sharedRawText = computed(() => {
  const raw = sharedDetail.value?.raw
  return raw ? JSON.stringify(raw, null, 2) : ''
})

// --- 共享策略「本机复现回测」--------------------------------------------------
// 共享库只有元数据、没有可执行代码：用同族模板 + 共享库参数生成一份本机策略再回测，
// 结果不等于原实现，这一点必须在确认框和结果里都写明。
const reproducingKey = ref('')
const reproVisible = ref(false)
const reproName = ref('')
const reproNote = ref('')
const reproResult = ref<LocalBacktestResult | null>(null)
const reproError = ref('')

function canReproduce(row: LibraryStrategy): boolean {
  return mapSharedToLocalTemplate(row) !== null
}

function reproHint(row: LibraryStrategy): string {
  const mapping = mapSharedToLocalTemplate(row)
  if (!mapping) return '这个策略族本机没有同族模板，无法复现（不会拿别的策略冒充）'
  return `按本机「${templateLabel(mapping.template)}」模板生成一份可回测策略。${mapping.note}`
}

async function reproduce(row: LibraryStrategy) {
  const mapping = mapSharedToLocalTemplate(row)
  if (!mapping) {
    ElMessage.warning('这个策略族本机没有同族模板，无法复现（不会拿别的策略冒充）')
    return
  }
  try {
    await ElMessageBox.confirm(
      `${mapping.note} 用本机「${templateLabel(mapping.template)}」模板生成「共享复现 · ${row.name}」，并立刻回测 600519 / 500 根日线。`,
      '共享策略复现回测',
      { type: 'warning', confirmButtonText: '复现并回测', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  reproducingKey.value = row.key
  reproError.value = ''
  reproResult.value = null
  try {
    const resp = await generateLocalStrategy({
      name: `共享复现 · ${row.name}`,
      template: mapping.template,
      description: mapping.note,
      params: mapping.params,
      auto_backtest: true,
      backtest_market: 'USHA',
      backtest_code: '600519',
      backtest_count: 500
    })
    if (!resp.ok) throw new Error(resp.error || '本机生成失败')
    reproName.value = `共享复现 · ${row.name}`
    reproNote.value = mapping.note
    reproResult.value = resp.backtest ?? null
    if (!resp.backtest) {
      reproError.value = '策略已生成，但这次没有回测结果（行情或 K 线不可用）'
    } else if (resp.backtest.error || resp.backtest.status === 'failed') {
      reproError.value = resp.backtest.error || '回测失败（行情或 K 线不可用）'
    }
    reproVisible.value = true
    await load()
  } catch (e) {
    reproError.value = (e as Error)?.message || '复现失败'
    reproVisible.value = true
  } finally {
    reproducingKey.value = ''
  }
}

function winRateText(v: unknown): string {
  const n = typeof v === 'number' && Number.isFinite(v) ? v : null
  if (n === null) return '—'
  const pct = n > 0 && n <= 1 ? n * 100 : n
  return `${pct.toFixed(1)}%`
}

async function load() {
  loading.value = true
  lastError.value = ''
  sharedError.value = ''
  try {
    if (userStore.isOnline) {
      // 在线模式：本机库 + 云端镜像都要读。
      // 本机是唯一写入源（新增/编辑/发布都落本机），也是"转存 / 取消转存"的入口；
      // 只读云端会让这些动作在在线模式下彻底消失（曾发生过：整张本机表被条件隐藏）。
      // 两个数据源各自独立失败：本机引擎挂了不该把云端列表也清空。
      try {
        const localRes = await listLocalStrategies()
        strategies.value = localRes.items ?? []
      } catch (e) {
        strategies.value = []
        lastError.value = `读取本机策略失败：${(e as Error)?.message || '本机引擎不可用'}`
      }
      try {
        const rows = cloudRows(await getStrategyList({ pageNum: 1, pageSize: 100 }, 45_000))
        sharedStrategies.value = rows.map(cloudStrategyToRow)
        sharedLocked.value = false
      } catch (e) {
        sharedStrategies.value = []
        sharedError.value = `读取云端策略失败：${(e as Error)?.message || '接口异常'}`
      }
      return
    }
    // 单机模式：一次取两库，本机库给可操作的列表，共享库只读展示
    const res = await listLibraryStrategies()
    strategies.value = res.items
      .filter((i) => i.origin === 'local' && i.local)
      .map((i) => i.local as LocalStrategy)
    sharedStrategies.value = res.items.filter((i) => i.origin === 'shared')
    sharedLocked.value = res.sharedLocked === true
    for (const msg of res.errors) {
      if (msg.startsWith('共享库读取失败')) sharedError.value = msg
      else lastError.value = msg
    }
  } catch (e) {
    strategies.value = []
    sharedStrategies.value = []
    if (userStore.isOnline) {
      sharedError.value = `读取策略列表失败：${(e as Error)?.message || '接口异常'}`
    } else {
      lastError.value = `读取策略列表失败：${(e as Error)?.message || '接口异常'}`
    }
  } finally {
    loading.value = false
  }
}

// --- 发布 / 撤回发布 ----------------------------------------------------------
// 「发布」= draft → verified；stopped 按状态机先回 draft 再发布（一次点击走完）。
// 「撤回发布」= verified → draft，撤回后就不能再启动运行。

async function publish(row: LocalStrategy) {
  try {
    await ElMessageBox.confirm(
      `发布「${row.name}」后即可启动运行（模拟/实盘）。建议先在「回测」页跑一次再发布。`,
      '发布策略',
      { type: 'warning', confirmButtonText: '发布', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  busyId.value = row.id
  try {
    if (row.status === 'stopped') await transitionLocalStrategy(row.id, 'draft')
    await transitionLocalStrategy(row.id, 'verified')
    ElMessage.success('已发布：现在可以启动运行')
    await load()
  } catch (e) {
    ElMessage.error(`发布失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    busyId.value = ''
  }
}

async function unpublish(row: LocalStrategy) {
  try {
    await ElMessageBox.confirm(
      `撤回发布后「${row.name}」回到草稿状态，不能再启动运行（已在跑的实例不受影响）。`,
      '撤回发布',
      { type: 'warning', confirmButtonText: '撤回', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  busyId.value = row.id
  try {
    await transitionLocalStrategy(row.id, 'draft')
    ElMessage.success('已撤回发布，策略回到草稿')
    await load()
  } catch (e) {
    ElMessage.error(`撤回失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    busyId.value = ''
  }
}

// --- 启动运行 / 删除 ----------------------------------------------------------

function startRun(row: LocalStrategy) {
  if (!canRun(row.status)) {
    ElMessage.warning('策略还没发布：先点「发布」，发布后才能启动运行')
    return
  }
  void router.push({ path: '/agent/runs', query: { strategyId: row.id } })
}

/** 运行中的策略去运行页查看/停止（本页不重复提供启停） */
function gotoRuns(row: LocalStrategy) {
  void router.push({ path: '/agent/runs', query: { strategyId: row.id } })
}

// --- 云端策略：发布 / 部署模拟盘 -----------------------------------------------
// 这两步是"新增 → 保存 → 回测 → 运行"的最后一段：云端草稿不能直接部署，
// 必须先发布；发布后建一个模拟实例并启动，运行页才能看到它。
// 早期这里只给"打开网页端管理"，个人端路由白名单不放行 /quant/strategy，
// 点击会被重定向回工作台 → 表现为按钮没反应、流程断在部署前。

/** 正在处理中的云端策略 key（按钮 loading，避免重复点） */
const cloudActingKey = ref('')

function cloudStrategyId(row: LibraryStrategy): number {
  return Number((row.raw as Record<string, unknown> | undefined)?.strategyId ?? 0)
}

async function publishCloudRow(row: LibraryStrategy) {
  const sid = cloudStrategyId(row)
  if (!sid) {
    ElMessage.error('这条云端策略没有 strategyId，无法发布')
    return
  }
  try {
    await ElMessageBox.confirm(
      `发布「${row.name}」后即可部署模拟盘。建议先在「回测」页跑一次再发布。`,
      '发布云端策略',
      { type: 'warning', confirmButtonText: '发布', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  cloudActingKey.value = row.key
  try {
    await publishCloudStrategy(sid)
    ElMessage.success('已发布到云端：现在可以部署模拟盘')
    await load()
  } catch (e) {
    ElMessage.error(`发布失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    cloudActingKey.value = ''
  }
}

async function deployCloudRow(row: LibraryStrategy) {
  const sid = cloudStrategyId(row)
  if (!sid) {
    ElMessage.error('这条云端策略没有 strategyId，无法部署')
    return
  }
  if (row.status !== 'PUBLISHED') {
    ElMessage.warning('还没发布：先点「发布」，发布后才能部署模拟盘')
    return
  }
  try {
    await ElMessageBox.confirm(
      `为「${row.name}」创建一个模拟盘实例（初始资金 100,000.00，不接真实资金），并立即启动。`,
      '部署模拟盘',
      { type: 'info', confirmButtonText: '部署并启动', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  cloudActingKey.value = row.key
  try {
    await createSimInstance({ strategyId: sid, initialCapital: 100000 })
    // 创建接口的回包形态各版本不一（有的直接给 instanceId、有的套 data），
    // 统一改成"建完按 strategyId 反查最新实例"，再启动，避免绑定某一种回包。
    const res = await listSimInstances({ strategyId: sid, pageNum: 1, pageSize: 30 })
    // 回包可能被 axios 包了多层（{data:{data:{records}}} / {data:{records}} / {records}），
    // 逐层挖到 rows；挖不到就当成"找不到新建实例"，宁可不启动也不乱启动老实例。
    const root = res as unknown as Record<string, unknown>
    const lvl1 = root?.data as Record<string, unknown> | undefined
    const lvl2 = lvl1?.data as Record<string, unknown> | undefined
    const bag = (lvl2 ?? lvl1 ?? root) as Record<string, unknown> | undefined
    const rows = (Array.isArray(bag?.records) ? bag?.records : bag?.list) as
      | Array<{ id?: number; instanceId?: string; status?: string }>
      | undefined
    // 刚建的实例状态是 INIT；优先取 INIT 里 id 最大的那条，不能拿 running 的老实例顶替
    const idOf = (x: { id?: number }) => Number(x.id ?? 0)
    const inits = (rows || []).filter((x) => String(x.status || '').toUpperCase() === 'INIT')
    const latest = inits.length
      ? inits.reduce((a, b) => (idOf(b) > idOf(a) ? b : a))
      : (rows || []).reduce<{ id?: number } | null>((a, b) => (a && idOf(a) > idOf(b) ? a : b), null) as
        | { instanceId?: string }
        | null
    const instanceId = String((latest as { instanceId?: string } | null)?.instanceId || '')
    if (instanceId) await startSimInstance(instanceId)
    ElMessage.success('模拟盘实例已创建并启动，去「策略运行」查看')
    void router.push('/agent/runs')
  } catch (e) {
    ElMessage.error(`部署失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    cloudActingKey.value = ''
  }
}

async function removeStrategy(row: LocalStrategy) {
  if (RUNNING_STATUS.has(row.status || '')) {
    ElMessage.warning('策略正在运行：先到「策略运行」页停止，再删除')
    return
  }
  try {
    await ElMessageBox.confirm(
      `删除「${row.name}」？它的版本历史与回测记录会一并清除，无法恢复。`,
      '删除策略',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  busyId.value = row.id
  try {
    await deleteLocalStrategy(row.id)
    ElMessage.success('已删除')
    if (detail.value?.strategy.id === row.id) detailVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(`删除失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    busyId.value = ''
  }
}

// --- 转存到云端（D3 前置）----------------------------------------------------
// 只做"本机 → 云端策略库"这一步：上传 java 侧 /quant/strategy（originClientId 幂等），
// 成功后让本机引擎记账（storage_state=cloud_linked + cloud_id），云端运行的准入才有据可依。
// 上传是显式动作：先讲清楚"代码会上传并保存在云端"，用户确认后才发。

function isCloudLinked(row: LocalStrategy): boolean {
  return row.storage_state === 'cloud_linked' || Boolean(row.cloud_id)
}

/** 转存按钮的三态：未转存 / 已转存且已同步 / 已转存但本机有新版本 */
function syncStateOf(row: LocalStrategy) {
  return cloudSyncState(row)
}

/**
 * 转存/取消转存的前置：该策略不能正在云端运行（方案 §4 第 4 条）。
 *
 * 判断依据是服务端租约而不是本地标记——本地缓存说"没在跑"可能只是这台机器不知道。
 * 单机模式零出网，直接跳过（此时也根本不可能有云端运行）；查不到租约就拦住动作，
 * 宁可让用户重试一次，也不能在云端跑着的时候把代码覆盖掉或把副本摘掉。
 */
async function cloudRunBlockReason(row: LocalStrategy, actionLabel: string): Promise<string> {
  if (!userStore.isOnline || !row.cloud_id) return ''
  const cloudId = Number(row.cloud_id)
  if (!Number.isFinite(cloudId) || cloudId <= 0) return ''
  try {
    const lease = await getRunLeaseStatus(cloudId)
    const reason = cloudLeaseBlockReason(lease, actionLabel)
    return reason
  } catch (e) {
    return `查不到云端运行状态（${(e as Error)?.message || '租约接口不可达'}），为安全起见先不${actionLabel}，请检查网络后重试`
  }
}

/** 下拉菜单文案跟着同步态走：已同步就明确说"不用再传"，有改动就说"更新" */
function transferLabel(row: LocalStrategy): string {
  const state = syncStateOf(row)
  if (state === 'linked_synced') return '云端已是最新'
  if (state === 'linked_dirty') return `更新云端副本（本机 v${row.version}）`
  return '转存到云端'
}

async function transferToCloud(row: LocalStrategy) {
  if (!userStore.isOnline) {
    ElMessage.warning('转存到云端需要在线模式：先到「模式选择」切到在线并登录，再回来转存')
    return
  }
  const state = syncStateOf(row)
  if (state === 'linked_synced') {
    ElMessage.info(
      `「${row.name}」的云端副本已是最新（本机 v${row.version} / 云端 v${row.rev || row.version}），没有新版本要上传`
    )
    return
  }
  const isUpdate = state === 'linked_dirty'
  const blockReason = await cloudRunBlockReason(row, isUpdate ? '覆盖云端副本' : '转存到云端')
  if (blockReason) {
    ElMessage.warning(blockReason)
    return
  }
  try {
    await ElMessageBox.confirm(
      isUpdate
        ? `本机已更新到 v${row.version}，云端副本还停在 v${row.rev || 0}。\n\n` +
            '继续会把本机最新代码覆盖到云端同一份记录（不会新建重复策略）；' +
            '如果云端那份在网页端被改过，这次覆盖会以本机为准。'
        : `把「${row.name}」的最新版本代码上传到云端策略库？\n\n` +
            '上传后云端会保存一份可运行的副本（同一份策略重复转存只更新、不会堆重复记录），' +
            '本机仍保留原件；之后在在线模式下即可选择「云端运行」。',
      isUpdate ? '更新云端副本' : '转存到云端',
      {
        type: isUpdate ? 'warning' : 'warning',
        confirmButtonText: isUpdate ? '覆盖云端副本' : '上传并转存',
        cancelButtonText: '取消'
      }
    )
  } catch {
    return
  }
  busyId.value = row.id
  try {
    const r = await uploadLocalStrategyToCloud(row.id, row.name)
    ElMessage.success(
      isUpdate
        ? `云端副本已更新到 v${r.strategy.version}（云端 id ${r.cloudId}）`
        : `已转存到云端（云端 id ${r.cloudId}）：在线模式下启动弹窗可选「云端」`
    )
    await load()
  } catch (e) {
    const err = e as Error & { cloudId?: string; conflict?: boolean }
    if (err.conflict) {
      // 版本冲突：云端副本比这次转存新，已落一条冲突待裁决——重试只会再造一条
      ElMessage.warning(`${err.message}。请到「账户管理 · 同步冲突」里裁决（保留本地 / 使用云端）`)
      await load()
    } else if (err.cloudId) {
      // 云端已落库、本机没记住位置：不要谎报失败，也别让用户重复上传
      ElMessage.error(`云端已保存（id ${err.cloudId}），但本机记账失败：${err.message}`)
      await load()
    } else {
      ElMessage.error(`转存失败：${err.message || '云端接口异常'}`)
    }
  } finally {
    busyId.value = ''
  }
}

/**
 * 取消转存（二期）：本机退回 local_only，之后成交只留本机。
 * 允许在单机模式执行——这本来就是"把数据收回本地"的动作，不需要出网。
 */
async function unlinkFromCloud(row: LocalStrategy) {
  if (!isCloudLinked(row)) {
    ElMessage.info(`「${row.name}」本来就没有云端副本`)
    return
  }
  const blockReason = await cloudRunBlockReason(row, '取消转存')
  if (blockReason) {
    ElMessage.warning(blockReason)
    return
  }
  try {
    await ElMessageBox.confirm(
      `取消「${row.name}」的云端转存？\n\n` +
        '取消后：本机策略照常运行与记录，但新成交、持仓变化只留本机，不再上传云端；' +
        '云端已有那份副本不会自动删除（需要的话到网页端「策略管理」删除）。' +
        '\n\n已经上传过的历史成交仍留在云端账本，不会回撤。',
      '取消云端转存',
      { type: 'warning', confirmButtonText: '取消转存，只留本机', cancelButtonText: '再想想' }
    )
  } catch {
    return
  }
  busyId.value = row.id
  try {
    await unlinkLocalStrategyFromCloud(row.id)
    ElMessage.success(`「${row.name}」已取消转存：后续成交只保留在本机`)
    await load()
  } catch (e) {
    ElMessage.error(`取消转存失败：${(e as Error)?.message || '本机引擎不可用'}`)
  } finally {
    busyId.value = ''
  }
}

// --- 新增策略（一句话生成）----------------------------------------------------
// 本机确定性解析：认不出信号只反问、不编策略；假设补齐 + 过沙箱才允许保存。

const EXAMPLES = ['5 日 20 日均线金叉买入', 'RSI 超卖 25 买入', '布林上轨突破', 'MACD 金叉', 'KDJ 的 J 值小于 5 买入、大于 80 卖出']

const createVisible = ref(false)
const prompt = ref(EXAMPLES[0])
const drafting = ref(false)
const savingDraft = ref(false)
const draft = ref<LocalDraft | null>(null)
const clarify = ref<string[]>([])

function openCreate() {
  prompt.value = EXAMPLES[0]
  draft.value = null
  clarify.value = []
  createVisible.value = true
}

async function generateDraft() {
  if (!prompt.value.trim()) {
    ElMessage.warning('先写一句策略想法，例如「5 日 20 日均线金叉买入」')
    return
  }
  drafting.value = true
  clarify.value = []
  draft.value = null
  try {
    draft.value = await draftLocalStrategy({ prompt: prompt.value.trim() })
  } catch (e) {
    if (e instanceof LocalDraftClarifyError) clarify.value = e.questions
    else ElMessage.error(`生成草稿失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    drafting.value = false
  }
}

async function saveDraft(payload: {
  name: string
  assumptions: Record<string, string>
  syncToCloud?: boolean
}) {
  if (!draft.value) return
  savingDraft.value = true
  try {
    const resp = await saveLocalStrategyDraft({
      prompt: prompt.value.trim(),
      name: payload.name,
      code: draft.value.code,
      params: draft.value.params,
      assumptions: payload.assumptions,
      tags: ['local-ai']
    })
    if (!resp.ok || !resp.strategy) {
      ElMessage.error(resp.error || '沙箱未通过，草稿未保存')
      return
    }
    let cloudId = ''
    let cloudError = ''
    if (payload.syncToCloud && userStore.isOnline) {
      try {
        const uploaded = await uploadLocalStrategyToCloud(resp.strategy.id, resp.strategy.name)
        cloudId = uploaded.cloudId
      } catch (e) {
        cloudError = (e as Error)?.message || '云端接口异常'
      }
    }
    if (cloudId) {
      ElMessage.success(`已新增草稿 v${resp.strategy.version}，并同步到云端（id ${cloudId}）`)
    } else if (cloudError) {
      ElMessage.warning(`草稿已保存在本机，但同步云端失败：${cloudError}`)
    } else {
      ElMessage.success(`已新增草稿 v${resp.strategy.version}：发布后即可启动运行`)
    }
    createVisible.value = false
    draft.value = null
    await load()
    await openDetail(resp.strategy)
  } catch (e) {
    ElMessage.error(`保存失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    savingDraft.value = false
  }
}

// --- 详情 --------------------------------------------------------------------

const detailVisible = ref(false)
const detailLoading = ref(false)
const detailTab = ref('info')
const detail = ref<LocalStrategyDetail | null>(null)
const rollingBack = ref(false)

const detailParams = computed<{ key: string; value: string }[]>(() => {
  const params = (detail.value?.strategy.params || {}) as Record<string, unknown>
  const rows: { key: string; value: string }[] = []
  const assumptions = params.assumptions
  if (assumptions && typeof assumptions === 'object') {
    for (const [k, v] of Object.entries(assumptions as Record<string, unknown>)) {
      rows.push({ key: `假设 · ${k}`, value: String(v ?? '') })
    }
  }
  for (const [k, v] of Object.entries(params)) {
    if (k === 'assumptions') continue
    rows.push({ key: k, value: typeof v === 'object' ? JSON.stringify(v) : String(v ?? '') })
  }
  return rows
})

async function openDetail(row: LocalStrategy) {
  detailVisible.value = true
  detailTab.value = 'info'
  await loadDetail(row)
}

async function loadDetail(row: LocalStrategy) {
  detailLoading.value = true
  try {
    detail.value = await getLocalStrategyDetail(row.id)
  } catch (e) {
    // 详情接口失败时退回列表行数据：至少名称/状态/版本不是空的
    detail.value = { strategy: row, versions: [], backtests: [] }
    ElMessage.error(`读取详情失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    detailLoading.value = false
  }
}

/** 数据需求保存后：详情与列表都要跟上（列表里还挂着旧契约） */
async function onDataReqSaved() {
  const cur = detail.value?.strategy
  if (cur) await loadDetail(cur)
  void load()
}

async function rollbackTo(version: LocalStrategyVersion) {
  if (!detail.value) return
  try {
    await ElMessageBox.confirm(
      `回到 v${version.version}？会用该版本的代码与参数覆盖当前内容，并把策略退回草稿（需重新发布才能启动运行）。`,
      '版本回滚',
      { type: 'warning', confirmButtonText: '回滚', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  rollingBack.value = true
  try {
    await rollbackLocalStrategy(detail.value.strategy.id, version.version)
    ElMessage.success(`已回到 v${version.version}，策略已退回草稿`)
    const current = detail.value.strategy
    await load()
    await loadDetail(current)
  } catch (e) {
    ElMessage.error(`回滚失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    rollingBack.value = false
  }
}

function numOf(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

/** el-table 插槽的 row 是 DefaultRow，收敛回明细行类型 */
function asVersion(row: unknown): LocalStrategyVersion {
  return row as LocalStrategyVersion
}

function asBacktest(row: unknown): LocalStrategyBacktestRow {
  return row as LocalStrategyBacktestRow
}

function pctText(v: unknown): string {
  const n = numOf(v)
  return n === null ? '—' : `${n > 0 ? '+' : ''}${n.toFixed(2)}%`
}

/** 收益色：A 股口径，赚红亏绿，0/缺值保持中性 */
function pnlTone(v: unknown): string {
  const n = numOf(v)
  if (n === null || n === 0) return ''
  return n > 0 ? 'pnl-up' : 'pnl-down'
}

/** 最大回撤在库里是正数幅度，展示成 -x.xx% 才是回撤的读法 */
function drawdownText(v: unknown): string {
  const n = numOf(v)
  if (n === null) return '—'
  return `${n > 0 ? '-' : ''}${n.toFixed(2)}%`
}

function btBars(row: LocalStrategyBacktestRow): string {
  const bars = numOf(row.result?.bars)
  return bars === null ? String(row.count ?? '—') : String(bars)
}

function btSource(row: LocalStrategyBacktestRow): string {
  const src = row.result?.market_source
  if (typeof src !== 'string' || !src) return '—'
  if (src === 'offline_sample') return '内置样例行情'
  if (src === 'local_store') return '本地缓存日线'
  if (src === 'local_store_fallback') return '本地缓存（网关不可用）'
  return '真实行情'
}

function runFromDetail() {
  if (!detail.value) return
  const row = detail.value.strategy
  detailVisible.value = false
  startRun(row)
}

onMounted(load)
</script>

<template>
  <div class="sd-page">
    <div class="sd-head">
      <div>
        <h2>策略开发</h2>
        <p class="sd-sub">
          <template v-if="userStore.isOnline">
            {{ onlineHeaderSummary(strategies.length, linkedCount, sharedStrategies.length) }}
          </template>
          <template v-else>
            本机 {{ strategies.length }} 份 · 已发布 {{ publishedCount }} 份（含运行中） · 运行中
            {{ runningCount }} 份 · 已停用
            {{ stoppedCount }} 份。启动运行时要求策略处于「已发布」状态，启动它的状态会转为运行中。
            <template v-if="!sharedLocked">
              · 共享库 {{ sharedStrategies.length }} 份（只读，与网页端策略管理同源）
            </template>
          </template>
        </p>
      </div>
      <div class="sd-head-actions">
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
        <el-button size="small" type="primary" @click="openCreate">新增策略</el-button>
      </div>
    </div>

    <el-alert
      v-if="userStore.isOnline"
      type="info"
      :closable="false"
      show-icon
      class="sd-name-alert"
      :title="ONLINE_STRATEGY_NOTE"
    />

    <el-alert v-if="lastError && !userStore.isOnline" type="warning" :closable="false" show-icon :title="lastError">
      <el-button size="small" plain @click="load">重试</el-button>
    </el-alert>

    <el-alert
      v-if="!userStore.isOnline && (duplicateNames.length || demoCount)"
      type="info"
      :closable="false"
      show-icon
      class="sd-name-alert"
    >
      <template #title>
        <span v-if="duplicateNames.length">
          有重名策略（{{ duplicateNames.join('、') }}），删除或发布前请先看清名称。
        </span>
        <span v-if="demoCount">其中 {{ demoCount }} 份是示例/内置策略，带「示例」角标，可优先忽略。</span>
      </template>
    </el-alert>

    <!-- 本机策略表：两种模式都显示。本机是唯一写入源，在线模式也要能看到"哪些还没转存"，
         否则转存/取消转存这些动作在在线模式下反而找不到入口。 -->
    <div class="sd-shared-head sd-local-head">
      <h3>本机策略 <em>({{ strategies.length }})</em></h3>
      <span class="sd-shared-hint">
        {{ linkedCount }} 份已转存云端 · 其余只在本机（成交不上云）
      </span>
    </div>
    <div class="sd-toolbar">
      <el-input
        v-model="keyword"
        size="small"
        placeholder="搜索策略名称"
        clearable
        style="width: 220px"
        aria-label="搜索策略名称"
      />
      <el-select v-model="statusFilter" size="small" style="width: 160px" aria-label="状态筛选">
        <el-option v-for="s in STATUS_FILTERS" :key="s.value" :label="s.label" :value="s.value" />
      </el-select>
      <el-checkbox
        v-if="duplicateNames.length"
        v-model="onlyDuplicate"
        size="small"
        class="sd-only-dup"
      >
        只看重名（{{ duplicateNames.length }} 组）
      </el-checkbox>
      <span class="sd-count">显示 {{ filtered.length }} / {{ strategies.length }}</span>
    </div>

    <div class="sd-table">
      <el-table :data="filtered" v-loading="loading" size="small" row-key="id">
        <template #empty>
          <StateBlock
            type="empty"
            :title="emptyView.title"
            :description="emptyView.description"
            :action-text="emptyView.actionText"
            action-type="primary"
            @action="onEmptyAction"
          />
        </template>

        <el-table-column label="策略名称" :min-width="narrow ? 160 : 180" show-overflow-tooltip>
          <template #default="{ row }">
            <span>{{ asStrategy(row).name }}</span>
            <el-tag v-if="isDemo(asStrategy(row))" size="small" type="info" effect="plain" class="sd-demo-tag">
              示例
            </el-tag>
            <el-tag
              v-if="syncStateOf(asStrategy(row)) === 'linked_synced'"
              size="small"
              type="success"
              effect="plain"
              class="sd-demo-tag"
              :title="`云端副本 id：${asStrategy(row).cloud_id || '已记录'}（已与本机 v${asStrategy(row).version} 同步）`"
            >
              云端
            </el-tag>
            <el-tag
              v-else-if="syncStateOf(asStrategy(row)) === 'linked_dirty'"
              size="small"
              type="warning"
              effect="plain"
              class="sd-demo-tag"
              :title="`本机已更新到 v${asStrategy(row).version}，云端仍是 v${asStrategy(row).rev || 0}：转存一次才会同步`"
            >
              云端 · 待更新
            </el-tag>
            <el-tag
              v-else
              size="small"
              type="info"
              effect="plain"
              class="sd-demo-tag"
              title="数据只在本机：该策略的成交、持仓与运行记录不上传云端"
            >
              仅本机
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" :width="narrow ? 108 : 116">
          <template #default="{ row }">
            <el-tag size="small" :type="statusMeta(asStrategy(row).status).tag" effect="plain">
              {{ statusMeta(asStrategy(row).status).text }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="版本" :width="narrow ? 86 : 92" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="sd-version">v{{ asStrategy(row).version }}</span>
          </template>
        </el-table-column>
        <el-table-column label="标的" :width="narrow ? 74 : 84" show-overflow-tooltip>
          <template #default="{ row }">{{ symbolOf(asStrategy(row)) }}</template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="来源" width="96" show-overflow-tooltip>
          <template #default="{ row }">{{ originOf(asStrategy(row)) }}</template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="更新时间" width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ fmtTime(asStrategy(row).updated_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" :width="narrow ? 142 : 152" fixed="right">
          <template #default="{ row }">
            <!-- 运行中：本页不重复启停，只给去运行页 -->
            <el-button
              v-if="RUNNING_STATUS.has(asStrategy(row).status || '')"
              size="small"
              type="primary"
              plain
              @click="gotoRuns(asStrategy(row))"
            >
              去运行页
            </el-button>
            <!-- 草稿 / 已停用：直接把「发布」摆出来，不再藏进 ··· 菜单 -->
            <el-button
              v-else-if="isUnpublished(asStrategy(row).status)"
              size="small"
              type="primary"
              :loading="busyId === asStrategy(row).id"
              @click="publish(asStrategy(row))"
            >
              发布
            </el-button>
            <el-tooltip v-else placement="top" content="到「策略运行」页选择模拟或实盘启动">
              <el-button size="small" type="primary" @click="startRun(asStrategy(row))">
                启动运行
              </el-button>
            </el-tooltip>
            <!-- B11：次要操作收进「···」，避免文字按钮并排误触；删除仍在二次确认 -->
            <el-dropdown trigger="click" @command="onMoreCommand">
              <button
                class="sd-more-btn"
                :aria-label="`更多操作：${asStrategy(row).name}`"
              >
                ···
              </button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item :command="{ action: 'detail', row: asStrategy(row) }">
                    详情
                  </el-dropdown-item>
                  <el-dropdown-item
                    v-if="asStrategy(row).status === 'verified'"
                    :command="{ action: 'unpublish', row: asStrategy(row) }"
                    :disabled="busyId === asStrategy(row).id"
                  >
                    撤回发布
                  </el-dropdown-item>
                  <el-dropdown-item
                    :command="{ action: 'transfer', row: asStrategy(row) }"
                    :disabled="busyId === asStrategy(row).id || syncStateOf(asStrategy(row)) === 'linked_synced'"
                  >
                    {{ transferLabel(asStrategy(row)) }}
                  </el-dropdown-item>
                  <el-dropdown-item
                    v-if="isCloudLinked(asStrategy(row))"
                    :command="{ action: 'unlink', row: asStrategy(row) }"
                    :disabled="busyId === asStrategy(row).id"
                  >
                    取消转存（只留本机）
                  </el-dropdown-item>
                  <el-dropdown-item
                    :command="{ action: 'delete', row: asStrategy(row) }"
                    :disabled="busyId === asStrategy(row).id"
                    divided
                  >
                    删除
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <p class="sd-hint">
      草稿 → 发布 → 已发布（可启动运行）；撤回发布回到草稿。回测在「回测」页跑，启停与持仓在「策略运行」页。
    </p>

    <!-- 共享策略库：在线模式下与网页端「策略管理」同一份数据（/quant/strategy/list），只读 -->
    <section v-if="!sharedLocked" class="sd-shared">
      <div class="sd-shared-head">
        <h3>{{ userStore.isOnline ? '云端策略' : '共享策略库' }} <em>({{ sharedStrategies.length }})</em></h3>
        <span class="sd-shared-hint">
          {{ userStore.isOnline ? '与网页端「策略管理」同源 · 可发布/部署' : '与网页端「策略管理」同源 · 只读' }}
        </span>
      </div>

      <el-alert
        v-if="sharedError"
        type="warning"
        :closable="false"
        show-icon
        :title="sharedError"
      >
        <el-button size="small" plain @click="load">重试</el-button>
      </el-alert>
      <el-table
        v-else
        v-loading="loading"
        :data="sharedStrategies"
        size="small"
        row-key="key"
      >
        <template #empty>
          <StateBlock
            type="empty"
            size="small"
            :title="loading ? '正在读取…' : (userStore.isOnline ? '云端账号下还没有策略' : '共享库还没有策略')"
            :description="loading ? '云端策略列表加载中，稍候。' : (userStore.isOnline ? '到网页端「策略管理」新建或发布策略后，这里会同步显示。' : '团队/云端发布策略后会出现在这里；本机库的策略仍在上面那张表')"
          />
        </template>
        <el-table-column label="策略名称" :min-width="narrow ? 160 : 180" show-overflow-tooltip>
          <template #default="{ row }">
            <span>{{ row.name }}</span>
            <el-tag size="small" type="info" effect="plain" class="sd-demo-tag">{{ userStore.isOnline ? '云端' : '共享' }}</el-tag>
            <el-tag
              v-if="isLocalMirror(asShared(row))"
              size="small"
              type="success"
              effect="plain"
              class="sd-demo-tag"
              title="这条云端副本由本机策略转存而来；改代码请在本机改完再更新云端副本"
            >
              本机转存
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" :width="narrow ? 108 : 116">
          <template #default="{ row }">
            <el-tag size="small" :type="sharedStatusMeta(row.status).tag" effect="plain">
              {{ sharedStatusMeta(row.status).text }}
            </el-tag>
          </template>
        </el-table-column>
        <!-- 窄窗口：版本 UUID 太长且操作列占位固定，先收起（详情里仍可查看） -->
        <el-table-column v-if="!narrow" label="版本" width="96" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="sd-version">{{ sharedVersion(asShared(row)) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="说明" :min-width="narrow ? 140 : 160" show-overflow-tooltip>
          <template #default="{ row }">{{ row.description || '—' }}</template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="创建时间" width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" :width="narrow ? (userStore.isOnline ? 176 : 148) : (userStore.isOnline ? 190 : 152)" fixed="right">
          <template #default="{ row }">
            <template v-if="userStore.isOnline">
              <el-button
                v-if="row.status === 'DRAFT'"
                link
                type="success"
                size="small"
                :loading="cloudActingKey === row.key"
                @click="publishCloudRow(asShared(row))"
              >
                发布
              </el-button>
              <el-button
                v-else-if="row.status === 'PUBLISHED'"
                link
                type="warning"
                size="small"
                :loading="cloudActingKey === row.key"
                @click="deployCloudRow(asShared(row))"
              >
                部署模拟盘
              </el-button>
              <el-tooltip v-else content="已下线：云端不能部署" placement="top">
                <span class="sd-version">—</span>
              </el-tooltip>
            </template>
            <el-tooltip v-else :content="reproHint(asShared(row))" placement="top">
              <el-button
                link
                type="primary"
                size="small"
                :loading="reproducingKey === asShared(row).key"
                @click="reproduce(asShared(row))"
              >
                复现回测
              </el-button>
            </el-tooltip>
            <el-button link type="primary" size="small" @click="openSharedDetail(asShared(row))">详情</el-button>
          </template>
        </el-table-column>
      </el-table>

      <p class="sd-hint">
        {{ userStore.isOnline
          ? '云端策略：草稿可「发布」，已发布可「部署模拟盘」（建实例并启动，去「策略运行」查看）；改代码、改参数请点上方「打开网页端管理」。'
          : '共享库只存策略元数据、没有可执行代码：本机不能直接发布或运行。点「复现回测」会用同族本机模板生成一份「共享复现」策略再回测，结果不等于原实现。' }}
      </p>
    </section>

    <!-- 新增策略：一句话 → 草稿卡（必填假设补齐 + 沙箱通过才可保存；标的可留空） -->
    <el-dialog v-model="createVisible" title="新增策略 · 一句话生成" width="720px" class="sd-create">
      <p class="sd-note">本机生成，不联网。写法要能认出信号类型；标的可写可不写，不写就由引擎开盘自动选股。</p>
      <div class="sd-prompt-row">
        <el-input
          v-model="prompt"
          placeholder="例如：5 日 20 日均线金叉买入"
          @keyup.enter="generateDraft"
        />
        <el-button type="primary" :loading="drafting" @click="generateDraft">生成草稿</el-button>
      </div>
      <div class="sd-chips">
        <span v-for="ex in EXAMPLES" :key="ex" class="sd-chip" @click="prompt = ex">{{ ex }}</span>
      </div>

      <el-alert
        v-if="clarify.length"
        type="info"
        :closable="false"
        show-icon
        title="没认出想用哪类信号，换个说法再试"
      >
        <ul class="sd-questions">
          <li v-for="q in clarify" :key="q">{{ q }}</li>
        </ul>
      </el-alert>

      <StrategyDraftCard v-if="draft" :draft="draft" :can-sync-to-cloud="userStore.isOnline" @save="saveDraft" />
      <div v-if="draft && savingDraft" class="sd-note">保存中…</div>

      <template #footer>
        <el-button @click="createVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 详情：基本信息 / 参数 / 代码 / 版本记录 / 回测记录 -->
    <el-dialog v-model="detailVisible" title="策略详情" width="860px" class="sd-detail">
      <div v-if="detail" v-loading="detailLoading">
        <div class="sd-detail-head">
          <span class="sd-detail-name">{{ detail.strategy.name }}</span>
          <el-tag size="small" :type="statusMeta(detail.strategy.status).tag" effect="plain">
            {{ statusMeta(detail.strategy.status).text }}
          </el-tag>
          <span class="sd-version">v{{ detail.strategy.version }}</span>
        </div>

        <StrategyDataReqEditor :strategy="detail.strategy" @saved="onDataReqSaved" />

        <el-tabs v-model="detailTab">
          <el-tab-pane label="基本信息" name="info">
            <div class="sd-meta">
              <div><span>策略 ID</span><b class="mono">{{ detail.strategy.id }}</b></div>
              <div><span>标的</span><b>{{ symbolOf(detail.strategy) }}</b></div>
              <div><span>来源</span><b>{{ originOf(detail.strategy) }}</b></div>
              <div><span>创建时间</span><b>{{ fmtTime(detail.strategy.created_at) }}</b></div>
              <div><span>更新时间</span><b>{{ fmtTime(detail.strategy.updated_at) }}</b></div>
              <div><span>标签</span><b>{{ (detail.strategy.tags || []).join('、') || '—' }}</b></div>
            </div>
            <div class="sd-sec">
              <h4>策略说明</h4>
              <div class="sd-text">{{ detail.strategy.explanation || '—' }}</div>
            </div>
            <div class="sd-sec">
              <h4>描述</h4>
              <div class="sd-text">{{ detail.strategy.description || '—' }}</div>
            </div>
          </el-tab-pane>

          <el-tab-pane label="参数" name="params">
            <el-table v-if="detailParams.length" :data="detailParams" size="small" border>
              <el-table-column prop="key" label="参数" width="240" />
              <el-table-column prop="value" label="值" />
            </el-table>
            <StateBlock v-else type="empty" size="small" title="这份策略没有参数记录" />
          </el-tab-pane>

          <el-tab-pane label="代码" name="code">
            <pre v-if="detail.strategy.code" class="sd-code">{{ detail.strategy.code }}</pre>
            <StateBlock v-else type="empty" size="small" title="详情里没有返回源码" description="版本记录里的代码可以对照" />
          </el-tab-pane>

          <el-tab-pane label="版本记录" name="versions">
            <el-table v-if="detail.versions.length" :data="detail.versions" size="small">
              <el-table-column label="版本" width="90">
                <template #default="{ row }">
                  <span class="sd-version">v{{ row.version }}</span>
                </template>
              </el-table-column>
              <el-table-column label="创建时间" width="170">
                <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
              </el-table-column>
              <el-table-column label="操作" width="150">
                <template #default="{ row }">
                  <el-button
                    size="small"
                    type="primary"
                    plain
                    :disabled="detail && row.version === detail.strategy.version"
                    :loading="rollingBack"
                    @click="rollbackTo(asVersion(row))"
                  >
                    回滚到此版本
                  </el-button>
                </template>
              </el-table-column>
            </el-table>
            <StateBlock v-else type="empty" size="small" title="还没有版本记录" />
          </el-tab-pane>

          <el-tab-pane label="回测记录" name="backtests">
            <el-table v-if="detail.backtests.length" :data="detail.backtests" size="small">
              <el-table-column label="时间" width="160">
                <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
              </el-table-column>
              <el-table-column label="标的" width="110">
                <template #default="{ row }">{{ row.code || '—' }}</template>
              </el-table-column>
              <el-table-column label="K 线" width="90">
                <template #default="{ row }">{{ btBars(asBacktest(row)) }}</template>
              </el-table-column>
              <el-table-column label="总收益" width="110">
                <template #default="{ row }">
                  <span :class="pnlTone(row.result?.return_pct)">{{ pctText(row.result?.return_pct) }}</span>
                </template>
              </el-table-column>
              <el-table-column label="最大回撤" width="110">
                <template #default="{ row }">{{ drawdownText(row.result?.max_drawdown_pct) }}</template>
              </el-table-column>
              <el-table-column label="行情源">
                <template #default="{ row }">{{ btSource(asBacktest(row)) }}</template>
              </el-table-column>
            </el-table>
            <StateBlock
              v-else
              type="empty"
              size="small"
              title="还没有回测记录"
              description="到「回测」页选这份策略跑一次，结果会记在这里"
            />
          </el-tab-pane>
        </el-tabs>
      </div>

      <template #footer>
        <el-button @click="detailVisible = false">关闭</el-button>
        <el-button v-if="detail && canRun(detail.strategy.status)" type="primary" @click="runFromDetail">
          启动运行
        </el-button>
      </template>
    </el-dialog>

    <!-- 共享策略详情：只读；共享库没有可执行代码，所以不提供发布/运行 -->
    <el-dialog v-model="sharedDetailVisible" title="共享策略详情（只读）" width="760px" class="sd-detail">
      <div v-if="sharedDetail">
        <div class="sd-detail-head">
          <span class="sd-detail-name">{{ sharedDetail.name }}</span>
          <el-tag size="small" :type="sharedStatusMeta(sharedDetail.status).tag" effect="plain">
            {{ sharedStatusMeta(sharedDetail.status).text }}
          </el-tag>
          <span class="sd-version">{{ sharedDetail.version ? `v${sharedDetail.version}` : '—' }}</span>
        </div>

        <div class="sd-meta">
          <div><span>来源</span><b>共享库 · 只读</b></div>
          <div><span>创建时间</span><b>{{ fmtTime(sharedDetail.createdAt) }}</b></div>
          <div v-for="f in sharedDetailFields" :key="f.key">
            <span>{{ f.key }}</span><b class="mono">{{ f.value }}</b>
          </div>
        </div>

        <div class="sd-sec">
          <h4>说明</h4>
          <div class="sd-text">{{ sharedDetail.description || '—' }}</div>
        </div>

        <div class="sd-sec">
          <h4>原始记录</h4>
          <pre v-if="sharedRawText" class="sd-code">{{ sharedRawText }}</pre>
          <StateBlock v-else type="empty" size="small" title="没有返回原始记录" />
        </div>
      </div>
      <template #footer>
        <el-button @click="sharedDetailVisible = false">关闭</el-button>
      </template>
    </el-dialog>

    <!-- 复现回测结果：指标来自本机回测，口径必须带「不等于原实现」 -->
    <el-dialog v-model="reproVisible" title="共享策略复现回测" width="640px" class="sd-detail">
      <div v-if="reproError">
        <el-alert type="warning" :closable="false" show-icon :title="reproError" />
      </div>
      <template v-else-if="reproResult">
        <div class="sd-meta">
          <div><span>策略</span><b>{{ reproName }}</b></div>
          <div><span>K 线</span><b class="font-numeric">{{ reproResult.bars }}</b></div>
          <div><span>总收益</span><b class="font-numeric" :class="pnlTone(reproResult.return_pct)">{{ pctText(reproResult.return_pct) }}</b></div>
          <div><span>最大回撤</span><b class="font-numeric">{{ drawdownText(reproResult.max_drawdown_pct) }}</b></div>
          <div><span>胜率</span><b class="font-numeric">{{ winRateText(reproResult.trades?.win_rate) }}</b></div>
          <div><span>交易笔数</span><b class="font-numeric">{{ reproResult.trades?.total ?? '—' }}</b></div>
        </div>
        <el-alert type="info" :closable="false" show-icon :title="reproNote" />
      </template>
      <template #footer>
        <el-button @click="reproVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped lang="scss">
.sd-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
  padding: 16px;
  overflow: auto;
}

/* 页面本身是限高 + 纵向滚动：子项绝不能参与收缩。
   否则内容一超高，el-alert 这类 auto 高度的块会被压成 16px 只剩图标（真机复现于 2026-11-26）。 */
.sd-page > * {
  flex: 0 0 auto;
}

.sd-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.sd-head h2 {
  margin: 0;
  font-size: var(--kk-font-size-xl);
  color: var(--kk-text-primary);
}

.sd-sub {
  margin: 4px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}
.sd-name-alert {
  margin-bottom: 10px;
}
.sd-demo-tag {
  margin-left: 6px;
}
.sd-more-btn {
  margin-left: 6px;
  border: 1px solid var(--kk-border-card);
  background: transparent;
  color: var(--kk-text-muted);
  border-radius: var(--kk-radius-sm, 8px);
  width: 28px;
  height: 24px;
  line-height: 1;
  cursor: pointer;
}
.sd-more-btn:focus-visible {
  outline: 2px solid var(--kk-brand, var(--kk-primary));
  outline-offset: 1px;
}

.sd-head-actions {
  display: flex;
  gap: 8px;
}

.sd-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 10px 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.sd-count {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.sd-only-dup {
  height: 24px;
}

.sd-only-dup :deep(.el-checkbox__label) {
  font-size: var(--kk-font-size-sm);
}

.sd-table {
  padding: 8px 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

/* 本机策略表头：与下方表格贴住，云端的 .sd-shared 再隔开一段 */
.sd-local-head {
  margin-top: 14px;
}

.sd-shared {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.sd-shared-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}

.sd-shared-head h3 {
  margin: 0;
  font-size: var(--kk-font-size-md);
  color: var(--kk-text-primary);
}

.sd-shared-head em {
  font-style: normal;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.sd-shared-hint {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.sd-hint {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.sd-version {
  display: inline-block;
  padding: 1px 6px;
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-sm);
  color: var(--kk-color-primary);
  background: var(--kk-bg-card-hover);
  border-radius: var(--kk-radius-sm);
}
</style>

<!-- 对话框被 teleport 到 body：对话框内的排版单独写一份，类名带 sd- 前缀避免外溢 -->
<style lang="scss">
.sd-create .sd-note {
  margin: 0 0 10px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-muted);
}

.sd-create .sd-prompt-row {
  display: flex;
  gap: 8px;
  margin-bottom: 8px;
}

.sd-create .sd-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 10px;
}

.sd-create .sd-chip {
  padding: 2px 10px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  cursor: pointer;
  background: var(--kk-bg-card-hover);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-card-sm);
}

.sd-create .sd-chip:hover {
  border-color: var(--kk-color-primary);
}

.sd-create .sd-questions {
  margin: 4px 0 0;
  padding-left: 16px;
  font-size: var(--kk-font-size-sm);
}

.sd-detail .sd-detail-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
}

.sd-detail .sd-detail-name {
  font-size: var(--kk-font-size-lg);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.sd-detail .sd-version {
  display: inline-block;
  padding: 1px 6px;
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-sm);
  color: var(--kk-color-primary);
  background: var(--kk-bg-card-hover);
  border-radius: var(--kk-radius-sm);
}

.sd-detail .sd-meta {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
  gap: 8px 18px;
  padding: 10px 12px;
  margin-bottom: 14px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.sd-detail .sd-meta div {
  display: flex;
  gap: 8px;
  min-width: 0;
  font-size: var(--kk-font-size-sm);
}

.sd-detail .sd-meta span {
  flex: none;
  width: 62px;
  color: var(--kk-text-muted);
}

.sd-detail .sd-meta b {
  font-weight: 500;
  color: var(--kk-text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sd-detail .sd-meta b.mono {
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-xs);
}

.sd-detail .sd-sec {
  margin-bottom: 14px;
}

.sd-detail .sd-sec h4 {
  margin: 0 0 6px;
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-secondary);
}

.sd-detail .sd-text {
  padding: 10px 12px;
  font-size: var(--kk-font-size-body);
  line-height: 1.7;
  color: var(--kk-text-primary);
  white-space: pre-wrap;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.sd-detail .sd-code {
  max-height: 420px;
  margin: 0;
  padding: 12px;
  overflow: auto;
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-secondary);
  white-space: pre-wrap;
  word-break: break-all;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.pnl-up { color: var(--kk-finance-up); }
.pnl-down { color: var(--kk-finance-down); }
</style>
