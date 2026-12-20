<script setup lang="ts">
// 账户管理 —— 数据源跟随会话模式（这是"在线模式要和 vue 端数据同步"的落点）：
//   · 单机模式（STANDALONE）：读本机引擎 /api/accounts（guling-trader 的账号序号 slot），资金读本机模拟盘账本；
//   · 在线模式（ONLINE）：读服务端 /quant/account —— 与网页端（Vue 控制台）同一套数据、同一张台账表，
//     桌面端改完网页端立刻看到，反过来也一样；
//   · 在线但服务端不可达：回退本机数据，并在页头显著标注"未与服务端同步"及原因，绝不假装已同步。
// 写操作同理分模式：在线走服务端接口，单机走本机引擎，不做"两边各写一份"。
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox, type FormInstance, type FormRules } from 'element-plus'
import {
  createLocalAccount,
  deleteLocalAccount,
  getLocalAccounts,
  getLocalChannelAccount,
  getLocalOutboxPending,
  getLocalOutboxStats,
  getLocalPaperSummaryTyped,
  listLocalRuns,
  markLocalOutboxSkipped,
  switchLocalAccount,
  syncLocalOrderReceiptsToCloud,
  unblockLocalOutbox,
  unskipLocalOutbox,
  listLocalSyncConflicts,
  resolveLocalSyncConflict,
  type LocalSyncConflict,
  type LocalSyncResolution,
  updateLocalAccount,
  type LocalAccount,
  type LocalAccountsState,
  type LocalChannelAccount,
  type LocalOutboxPendingItem,
  type LocalOutboxStats,
  type LocalPaperSummary
} from '@/api/modules/local'
import { quantAccountApi, type ServerQuantAccount } from '@/api/modules/quantAccount'
import { claimAllLocalAccounts, dropSlotLink, slotOfCloudAccount } from '@/utils/account-claim'
import { reconcileApi, type ReconcileDiff, type ReconcileRunResult } from '@/api/modules/reconcile'
import { pullAllStreams } from '@/api/modules/sync-pull'
import { useUserStore } from '@/stores/user'
import { useNarrowViewport } from '@/composables/useNarrowViewport'
import { useTradingModeStore } from '@/stores/trading-mode'
import { resolveLiveChannel, DEFAULT_LIVE_CHANNEL } from '@/utils/live-channel'
import { channelLabelText } from '@/utils/channel-label'
import {
  accountsEmptyCopy,
  currentAccountEmptyText,
  type AccountsEmptyActionKey
} from '@/utils/account-empty'

const userStore = useUserStore()
/** 窄窗口：10 列台账会溢出，按宽度收起 ID/通道/账号/本机执行，保住金额与操作 */
const narrow = useNarrowViewport()
const tradingMode = useTradingModeStore()

// 资金快照按交易模式互斥：模拟态只读本机纸面账本，实盘态只读当前实盘通道的券商快照。
// 账户台账本身（slot/账户列表/新增账户）是配置，不属于资金口径，两种模式都要能管理。

/** 数据源：server=服务端（与网页端同一套）；local=本机引擎；fallback=在线但服务端不可达，临时看本机 */
const source = ref<'local' | 'server' | 'fallback'>('local')
const sourceLabel = computed(() =>
  source.value === 'server' ? '服务端 · 与网页端同步' : source.value === 'fallback' ? '本机引擎（未同步）' : '本机引擎'
)

const state = ref<LocalAccountsState | null>(null)
const serverAccounts = ref<ServerQuantAccount[]>([])
const paper = ref<LocalPaperSummary | null>(null)
const loading = ref(false)
const lastError = ref('')
const paperError = ref('')
const fallbackReason = ref('')
const switching = ref<number | null>(null)

/** 统一行模型：本机看 slot，服务端看 id，其余字段同名 */
interface AcctRow {
  key: string
  /** 本机模式用 */
  slot?: number
  /** 服务端模式用 */
  id?: number
  name: string
  broker: string
  accountNo: string
  /** 本机=启用开关；服务端=status 非 CLOSED */
  active: boolean
  status?: string
  accountType?: string
  cash?: number | string
  total?: number | string
  /** 单机账户的分配资金（元） */
  capital?: number
  /** 单机账户费率（小数） */
  commissionRate?: number
  minCommission?: number
  stampDutyRate?: number
  transferFeeRate?: number
  /** 在线模式：该云端账户已认领的本机 slot（P0-2 映射），未认领为 undefined */
  localSlot?: number
}

const rows = computed<AcctRow[]>(() => {
  if (source.value === 'server') {
    return serverAccounts.value.map((a) => ({
      key: `id-${a.id}`,
      id: a.id,
      name: a.accountName || '未命名账户',
      broker: a.channel || '—',
      accountNo: a.accountNo || '—',
      active: (a.status || '').toUpperCase() !== 'CLOSED',
      status: a.status,
      accountType: a.accountType,
      cash: a.cashAvailable,
      // 行内总资产与页头汇总同一口径：可用 + 冻结 + 持仓市值
      total: (() => {
        const cash = Number(a.cashAvailable)
        const mv = Number(a.marketValue)
        if (Number.isFinite(cash) && Number.isFinite(mv)) return cash + Number(a.cashFrozen ?? 0) + mv
        return a.totalAsset
      })(),
      localSlot: slotOfCloudAccount(a.id)?.slot
    }))
  }
  return (state.value?.accounts ?? []).map((a: LocalAccount) => ({
    key: `slot-${a.slot}`,
    slot: a.slot,
    name: a.name || '未命名',
    broker: a.broker || '未填',
    accountNo: a.account_no || '未填',
    active: a.enabled,
    capital: Number(a.capital ?? 0),
    commissionRate: Number(a.commission_rate ?? 0.0003),
    minCommission: Number(a.min_commission ?? 5),
    stampDutyRate: Number(a.stamp_duty_rate ?? 0.001),
    transferFeeRate: Number(a.transfer_fee_rate ?? 0.00001)
  }))
})

const localCurrent = computed(() => (source.value === 'server' ? null : (state.value?.current ?? null)))

/**
 * 空态口径：数据源 + 是否读不出来，统一由 `utils/account-empty` 给。
 * 之前三处各写一套（「服务端还没有账户」/「暂无账户」/「还没有账户，点右上角…」），
 * 回退态还会让人以为账户丢了。
 */
const emptyCopy = computed(() =>
  source.value === 'server'
    ? accountsEmptyCopy('server')
    : accountsEmptyCopy(source.value === 'fallback' ? 'fallback' : 'local', {
        hasError: Boolean(lastError.value)
      })
)

const currentEmptyText = computed(() =>
  currentAccountEmptyText(source.value === 'fallback' ? 'fallback' : 'local')
)

/** 空态里的出口：新建 / 把本机账户认领到服务端 / 重试读取 */
function onEmptyAction(key: AccountsEmptyActionKey) {
  if (key === 'create') openCreate()
  else if (key === 'claim') void claimLocalAccountsToLedger()
  else void load()
}

/**
 * 服务端资金：按账户汇总（服务端没有"当前账户"概念，每笔台账都挂在账户上）。
 * 总资产按「可用 + 冻结 + 持仓市值」现价重算，与网页端 `/quant/dashboard` 的 equity 同口径；
 * 账户行上的 totalAsset 是上次同步写进去的快照，行情一跳就会和网页端对不上。
 */
const serverTotals = computed(() => {
  const active = serverAccounts.value.filter((a) => (a.status || '').toUpperCase() !== 'CLOSED')
  const sum = (k: 'initialCapital' | 'cashAvailable' | 'marketValue' | 'realizedPnl') =>
    active.reduce((acc, a) => acc + Number(a[k] ?? 0), 0)
  const total = active.reduce((acc, a) => {
    const cash = Number(a.cashAvailable)
    const frozen = Number(a.cashFrozen ?? 0)
    const mv = Number(a.marketValue)
    if (Number.isFinite(cash) && Number.isFinite(mv)) return acc + cash + (frozen || 0) + mv
    return acc + Number(a.totalAsset ?? 0)
  }, 0)
  return {
    initial: sum('initialCapital'),
    cash: sum('cashAvailable'),
    marketValue: sum('marketValue'),
    total,
    realized: sum('realizedPnl')
  }
})
const positionCount = computed(() => Object.keys(paper.value?.positions ?? {}).length)

const dialogVisible = ref(false)
const saving = ref(false)
const editing = ref(false)
/** 校验走 el-form：弹窗打开时 ElMessage 会被遮罩压住，用户看不到"为什么存不了"，所以错误必须内联显示 */
const formRef = ref<FormInstance>()
const formRules = computed<FormRules>(() => ({
  name: [{ required: true, whitespace: true, message: '给账户起个名字，切换时才好认', trigger: 'blur' }]
}))
const form = reactive({
  slot: 1,
  id: 0,
  name: '',
  broker: '',
  account_no: '',
  enabled: true,
  accountType: 'SIM',
  initialCapital: 1000000,
  /** 单机账户的分配资金 */
  capital: 0,
  /** 费率按「万分之」展示，保存时换算成小数；印花税/过户费同理 */
  commissionWan: 3,
  minCommission: 5,
  stampWan: 10,
  transferWan: 0.1
})

async function load() {
  loading.value = true
  lastError.value = ''
  fallbackReason.value = ''

  if (!userStore.isStandalone) {
    // 在线模式：先服务端。成功就是唯一真源，不再叠加本机数据（两套混看比看不到更危险）
    try {
      const page = await quantAccountApi.list()
      serverAccounts.value = page.records ?? []
      source.value = 'server'
      state.value = null
      paper.value = null
      loading.value = false
      // P0-2：在线模式把本机 slot 账户认领到云端台账。这一步解决"两端各建户"：
      // 同一券商账号在云端只会有一行，本机 slot 只是它的执行句柄。
      void claimLocalAccountsToLedger()
      // P1：日终对账（每天自动跑一次，之后只读列表；手动按钮随时可重跑）
      void refreshReconcile(true)
      return
    } catch (e) {
      fallbackReason.value = (e as Error)?.message || '服务端不可达'
      source.value = 'fallback'
    }
  } else {
    source.value = 'local'
  }

  try {
    state.value = await getLocalAccounts()
  } catch (e) {
    lastError.value = (e as Error)?.message || '读取账户失败，先确认本机引擎已启动'
    state.value = null
  }

  // 资金快照按模式二选一：模拟态不碰券商接口，实盘态不读模拟账本。
  // 之前两边无条件双读再并列展示，正是"切了实盘还看见模拟数字"的来源。
  paper.value = null
  paperError.value = ''
  liveAccount.value = null
  liveAccountError.value = ''
  if (tradingMode.isLive) {
    await loadLiveAccount()
  } else {
    try {
      paper.value = await getLocalPaperSummaryTyped()
    } catch (e) {
      paper.value = null
      paperError.value = (e as Error)?.message || '模拟账户汇总读取失败'
    }
  }
  loading.value = false
}

// --- P0-2 本机账户 → 云端台账认领 ----------------------------------------------
// 在线模式下，本机引擎的 slot 账户只是个执行句柄，身份必须落到云端台账里同一行。
// 这里在打开账户页时静默对齐一次：同一 (broker, account_no, slot) 只会在云端建一个户，
// 已存在的只改名字、不动金额（云端台账才是资金权威）。
const claimBusy = ref(false)
const claimResult = ref<{ claimed: number; failed: number; skipped: number; at: string } | null>(null)
const claimError = ref('')

async function claimLocalAccountsToLedger() {
  if (source.value !== 'server' || claimBusy.value) return
  claimBusy.value = true
  claimError.value = ''
  try {
    const local = await getLocalAccounts()
    const all = local?.accounts ?? []
    // 没有券商账号的本机账户没法算唯一键——硬建户只会再造一个"两边各建"
    const claimable = all.filter((a) => (a.broker || '').trim() && (a.account_no || '').trim())
    const at = new Date().toLocaleTimeString('zh-CN', { hour12: false })
    if (!claimable.length) {
      claimResult.value = { claimed: 0, failed: 0, skipped: all.length, at }
      return
    }
    const { claimed, failed } = await claimAllLocalAccounts(claimable, {
      originClientId: userStore.userId ? `desktop:${userStore.userId}` : 'desktop'
    })
    claimResult.value = {
      claimed: claimed.length,
      failed: failed.length,
      skipped: all.length - claimable.length,
      at
    }
    if (claimed.length) {
      const page = await quantAccountApi.list()
      serverAccounts.value = page.records ?? []
    }
  } catch (e) {
    // 本机引擎没起/认领失败都不阻断账户页：云端台账照常展示，但必须显式告知
    console.warn('[P0-2] 本机账户认领到云端台账失败', e)
    claimError.value = (e as Error)?.message || '本机账户认领失败'
  } finally {
    claimBusy.value = false
  }
}

// --- P1 日终对账（只告警不改数）-----------------------------------------------
// 对账的目的不是把两端数字对齐，而是把"结构性错误"顶到用户面前：
// 有成交量却没成交记录（补传漏账）、流水没归到账户、台账总资产勾稽不平。
// 资金/持仓的口径差是常态，不在这里抹平，也不自动改任何金额。
const reconcileBusy = ref(false)
const reconcileOpen = ref(false)
const reconcileDiffs = ref<ReconcileDiff[]>([])
const reconcileResult = ref<ReconcileRunResult | null>(null)
const reconcileError = ref('')

const reconcileWarn = computed(
  () => reconcileDiffs.value.filter((d) => (d.severity || '').toUpperCase() === 'WARN').length
)

const reconcileTitle = computed(() => {
  if (reconcileError.value) return `对账状态读取失败：${reconcileError.value}`
  if (!reconcileResult.value && !reconcileDiffs.value.length) return '今日尚未对账'
  const warn = reconcileWarn.value
  if (warn > 0) return `对账发现 ${warn} 项需要处理（共 ${reconcileDiffs.value.length} 项待确认）`
  if (reconcileDiffs.value.length > 0) return `对账记录 ${reconcileDiffs.value.length} 项提示，无需处理`
  return '对账通过：没有发现漏账或勾稽不平'
})

// 交易日按本机时区算：toISOString 是 UTC，东八区 0-8 点会拿到昨天，对账会跑错日子
function reconcileToday() {
  const d = new Date()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${d.getFullYear()}-${m}-${day}`
}

async function refreshReconcile(autoRun = false) {
  if (source.value !== 'server') return
  reconcileError.value = ''
  const today = reconcileToday()
  // 每天只自动跑一次：run 是幂等 upsert，但没必要每次进页面都写一遍
  const lastRun = localStorage.getItem('kk.reconcile.lastRun')
  if (autoRun && lastRun !== today) {
    try {
      reconcileResult.value = await reconcileApi.run(today)
      localStorage.setItem('kk.reconcile.lastRun', today)
    } catch (e) {
      // 权限不足/服务不可达：不阻断账户页，用户仍可手动点，但需显式告知
      reconcileError.value = (e as Error)?.message || '自动对账失败'
    }
  }
  try {
    reconcileDiffs.value = await reconcileApi.diffs({ status: 'OPEN', limit: 50 })
  } catch (e) {
    reconcileDiffs.value = []
    reconcileError.value = (e as Error)?.message || '对账差异读取失败'
  }
}

async function runReconcile() {
  if (reconcileBusy.value) return
  reconcileBusy.value = true
  reconcileError.value = ''
  try {
    const today = reconcileToday()
    reconcileResult.value = await reconcileApi.run(today)
    localStorage.setItem('kk.reconcile.lastRun', today)
    reconcileDiffs.value = await reconcileApi.diffs({ status: 'OPEN', limit: 50 })
    if (reconcileDiffs.value.length === 0) ElMessage.success('对账通过：没有发现漏账或勾稽不平')
    else ElMessage.warning(`对账完成：${reconcileDiffs.value.length} 项待确认（其中 ${reconcileWarn.value} 项需要处理）`)
  } catch (e) {
    reconcileError.value = (e as Error)?.message || '对账失败'
    ElMessage.error((e as Error)?.message || '对账失败')
  } finally {
    reconcileBusy.value = false
  }
}

async function ackDiff(row: ReconcileDiff) {
  try {
    await reconcileApi.ack(row.id)
    reconcileDiffs.value = reconcileDiffs.value.filter((d) => d.id !== row.id)
    ElMessage.success('已标记知晓（明细再次变化会自动重开）')
  } catch (e) {
    ElMessage.error((e as Error)?.message || '操作失败')
  }
}

// --- 实盘资金账户同步（FQGate 只读回查，切到实盘后这里能看到券商侧的真实资金） ---
const liveAccount = ref<LocalChannelAccount | null>(null)
const liveAccountLoading = ref(false)
const liveAccountError = ref('')
const liveAccountAt = ref('')

const LIVE_MONEY_FIELDS: Array<{ key: 'totalAsset' | 'availableAmount' | 'marketValue' | 'dayProfit' | 'totalProfit'; label: string }> = [
  { key: 'totalAsset', label: '总资产' },
  { key: 'availableAmount', label: '可用资金' },
  { key: 'marketValue', label: '持仓市值' },
  { key: 'dayProfit', label: '当日盈亏' },
  { key: 'totalProfit', label: '累计盈亏' }
]

function fmtMoney(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—（券商未提供）'
  return v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function fmtSyncTime(): string {
  if (!liveAccountAt.value) return ''
  const d = new Date(liveAccountAt.value)
  return Number.isNaN(d.getTime()) ? liveAccountAt.value : d.toLocaleString('zh-CN', { hour12: false })
}

/** 实盘口径当前通道码：先看实盘 run，读不到就回落 fqgate（不让页面因取 run 失败而空白） */
const liveChannelCode = ref(DEFAULT_LIVE_CHANNEL)

async function resolveChannelCode(): Promise<string> {
  try {
    const res = await listLocalRuns()
    liveChannelCode.value = resolveLiveChannel(res.items ?? [])
  } catch {
    liveChannelCode.value = DEFAULT_LIVE_CHANNEL
  }
  return liveChannelCode.value
}

async function loadLiveAccount() {
  // 模拟态按钮不显示；这里再守一道，避免旧定时任务/残留调用拉回券商数据
  if (!tradingMode.isLive) return
  liveAccountLoading.value = true
  liveAccountError.value = ''
  try {
    // 通道跟着正在跑的实盘 run 走（FQGate / guling 都支持），不再写死 fqgate
    const channel = await resolveChannelCode()
    liveAccount.value = await getLocalChannelAccount(channel)
    liveAccountAt.value = liveAccount.value?.account?.observedAtUtc || new Date().toISOString()
  } catch (e) {
    liveAccount.value = null
    liveAccountError.value =
      (e as Error)?.message ||
      `读取实盘资金失败（本机引擎未启动或${channelLabelText(liveChannelCode.value)}不可用）`
  } finally {
    liveAccountLoading.value = false
  }
}

function openCreate() {
  editing.value = false
  const nextSlot = rows.value.reduce((max, a) => Math.max(max, a.slot ?? 0), 0) + 1
  form.slot = nextSlot
  form.id = 0
  form.name = ''
  form.broker = ''
  form.account_no = ''
  form.enabled = true
  form.accountType = 'SIM'
  form.initialCapital = 1000000
  form.capital = 100000
  form.commissionWan = 3
  form.minCommission = 5
  form.stampWan = 10
  form.transferWan = 0.1
  dialogVisible.value = true
}

function openEdit(row: AcctRow) {
  editing.value = true
  form.slot = row.slot ?? 0
  form.id = row.id ?? 0
  form.name = row.name
  form.broker = row.broker === '—' || row.broker === '未填' ? '' : row.broker
  form.account_no = row.accountNo === '—' || row.accountNo === '未填' ? '' : row.accountNo
  form.enabled = row.active
  form.accountType = row.accountType || 'SIM'
  form.capital = Number(row.capital ?? 0)
  form.commissionWan = Number(row.commissionRate ?? 0.0003) * 10000
  form.minCommission = Number(row.minCommission ?? 5)
  form.stampWan = Number(row.stampDutyRate ?? 0.001) * 10000
  form.transferWan = Number(row.transferFeeRate ?? 0.00001) * 10000
  dialogVisible.value = true
}

async function submit() {
  // 先跑表单校验：错误会显示在字段下方（弹窗内 ElMessage 会被遮罩挡住，等于没有反馈）
  if (formRef.value) {
    const ok = await formRef.value.validate().then(() => true).catch(() => false)
    if (!ok) return
  } else if (!form.name.trim()) {
    ElMessage.warning('给账户起个名字，切换时才好认')
    return
  }
  saving.value = true
  try {
    if (userStore.isStandalone) {
      // 单机：本机引擎的 slot 账户
      if (!Number.isInteger(form.slot) || form.slot < 1) {
        ElMessage.warning('账号序号（slot）必须是从 1 开始的整数')
        saving.value = false
        return
      }
      const feePayload = {
        commission_rate: Number(form.commissionWan) / 10000,
        min_commission: Number(form.minCommission) || 0,
        stamp_duty_rate: Number(form.stampWan) / 10000,
        transfer_fee_rate: Number(form.transferWan) / 10000
      }
      if (editing.value) {
        await updateLocalAccount(form.slot, {
          name: form.name.trim(),
          broker: form.broker.trim(),
          account_no: form.account_no.trim(),
          enabled: form.enabled,
          capital: Number(form.capital) || 0,
          ...feePayload
        })
        ElMessage.success('账户已更新')
      } else {
        await createLocalAccount({
          slot: form.slot,
          name: form.name.trim(),
          broker: form.broker.trim(),
          account_no: form.account_no.trim(),
          enabled: form.enabled,
          capital: Number(form.capital) || 0,
          ...feePayload
        })
        ElMessage.success('账户已添加')
      }
    } else {
      // 在线：服务端台账（与网页端同一张表）
      if (editing.value && form.id) {
        await quantAccountApi.update(form.id, {
          accountName: form.name.trim(),
          channel: form.broker.trim() || undefined,
          status: form.enabled ? 'ACTIVE' : 'FROZEN'
        })
        ElMessage.success('账户已更新（服务端）')
      } else {
        await quantAccountApi.create({
          accountName: form.name.trim(),
          accountType: form.accountType,
          channel: form.broker.trim() || undefined,
          initialCapital: Number(form.initialCapital) || 0
        })
        ElMessage.success('账户已创建（服务端）')
      }
    }
    dialogVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error((e as Error)?.message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function doSwitch(row: AcctRow) {
  if (source.value === 'server' || !row.slot) {
    ElMessage.info('服务端账户没有「当前账户」概念：每个台账账户各自记账，策略运行时按账户挑')
    return
  }
  switching.value = row.slot
  try {
    const r = await switchLocalAccount(row.slot)
    ElMessage.success(r.switched ? `已切到「${row.name || '账户 ' + row.slot}」` : r.reason || '已是当前账户')
    await load()
  } catch (e) {
    ElMessage.warning((e as Error)?.message || '切换失败')
  } finally {
    switching.value = null
  }
}

async function toggleEnabled(row: AcctRow, value: boolean) {
  try {
    if (source.value === 'server' && row.id) {
      await quantAccountApi.update(row.id, { status: value ? 'ACTIVE' : 'FROZEN' })
      ElMessage.success(value ? '账户已启用' : '账户已冻结')
    } else if (row.slot) {
      await updateLocalAccount(row.slot, { enabled: value })
      ElMessage.success(value ? '账户已启用' : '账户已停用')
    }
  } catch (e) {
    ElMessage.error((e as Error)?.message || '操作失败')
  } finally {
    await load()
  }
}

async function remove(row: AcctRow) {
  const isServer = source.value === 'server'
  try {
    await ElMessageBox.confirm(
      isServer
        ? `销户「${row.name}」？服务端要求账户无持仓才能销户，销户后不可再记账。`
        : `删除账户「${row.name || '账户 ' + row.slot}」？只删本机这条账户记录，不动券商侧账号。`,
      isServer ? '账户销户' : '删除账户',
      { type: 'warning', confirmButtonText: isServer ? '销户' : '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    if (isServer && row.id) await quantAccountApi.close(row.id)
    else if (row.slot) {
      await deleteLocalAccount(row.slot)
      // 删本机账户就断掉它和云端户的映射：否则云端那行会一直显示本机 slot 徽标，
      // 但那个 slot 已经不存在了（云端账户本身不删，它是台账权威）
      dropSlotLink(row.slot)
    }
    ElMessage.success(isServer ? '已销户' : '已删除')
    await load()
  } catch (e) {
    ElMessage.error((e as Error)?.message || '操作失败')
  }
}

function money(v: number | string | undefined): string {
  const n = Number(v)
  return Number.isFinite(n) ? n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '—'
}

// --- 账本同步状态条（双模式账本同步的可见面）---------------------------------
// 单机成交只落本机 outbox，切在线后才补传进云端账本。补传本身是静默后台能力，
// 但积压必须可见：用户要知道"有几笔成交还没进云端账本、失败了几笔"，而不是
// 无声重试到天荒地老。引擎不可达时 stats 拿不到 → 整条隐藏，绝不显示假 0。
const outbox = ref<LocalOutboxStats | null>(null)
const outboxStatsError = ref('')
const pushing = ref(false)

const syncEligible = computed(
  () => userStore.sessionMode === 'ONLINE' && userStore.isPersonalMode && !!userStore.userId
)

const outboxTitle = computed(() => {
  if (!outbox.value) return ''
  const parts: string[] = []
  if (outbox.value.pending > 0) parts.push(`${outbox.value.pending} 笔单机成交待补传`)
  if (outbox.value.localOnly > 0) {
    // 数据域隔离：策略未转存（或查不到归属）的回执不上传，只在本地保留
    parts.push(`其中 ${outbox.value.localOnly} 笔因策略未同步到云端仅留本机`)
  }
  if (outbox.value.retrying > 0) {
    parts.push(`其中 ${outbox.value.retrying} 笔在退避窗口内${retryEtaHint(outbox.value.earliestRetryAt)}自动重试`)
  }
  if (outbox.value.failed > 0) parts.push(`${outbox.value.failed} 笔此前补传失败`)
  if (outbox.value.blocked > 0) {
    parts.push(`${outbox.value.blocked} 笔已阻塞：云端认为归属不符，不会自动重试`)
  }
  if (outbox.value.skipped > 0) parts.push(`另有 ${outbox.value.skipped} 笔已跳过不补传`)
  return parts.join('；')
})

/** 退避窗口的最早到期时间 → "约 N 分钟后"；解析失败就退回不带时间的通用文案。 */
function retryEtaHint(earliest?: string | null): string {
  if (!earliest) return ''
  const t = new Date(earliest).getTime()
  if (!Number.isFinite(t)) return ''
  const mins = Math.max(1, Math.round((t - Date.now()) / 60000))
  return mins >= 60 ? `，最早约 ${Math.round(mins / 60)} 小时后` : `，最早约 ${mins} 分钟后`
}

async function refreshOutbox() {
  outboxStatsError.value = ''
  try {
    outbox.value = await getLocalOutboxStats()
  } catch (e) {
    outbox.value = null
    outboxStatsError.value = (e as Error)?.message || '读取失败'
  }
}

async function pushNow() {
  pushing.value = true
  try {
    // 手动补传绕过退避窗口（force）：用户点了按钮就是明确要求立刻试一次，
    // 比隔着窗口干等更符合直觉；失败仍会计入 attempts、重新排窗口。
    const r = await syncLocalOrderReceiptsToCloud(true)
    if (r.ok && r.confirmed > 0) ElMessage.success(`已补传 ${r.confirmed} 笔成交到云端账本`)
    else if (r.ok && r.pendingLeft > 0) ElMessage.info(`还有 ${r.pendingLeft} 笔在退避窗口内等待重试，到点会自动补传`)
    else if (r.ok && r.localOnly > 0) {
      // 数据域隔离的可见面：这些单属于未转存策略，按规则就不该上云
      ElMessage.info(`另有 ${r.localOnly} 笔所属策略未同步到云端，按隔离规则只保留在本机`)
    }
    else if (r.ok) ElMessage.info('暂无待补传的单机成交')
    else ElMessage.warning(r.error || '补传失败，稍后会自动重试')
  } catch (e) {
    ElMessage.warning((e as Error)?.message || '补传失败')
  } finally {
    pushing.value = false
    await refreshOutbox()
    // 抽屉开着时同步刷新明细：补传成功/失败都要立刻反映到列表里
    if (outboxDetailOpen.value) await loadOutboxItems()
  }
}

// 明细抽屉：补传一直失败时用户要能看到"是哪几笔、错在哪"，
// 否则只有一个数字积压在那里，既不敢关客户端也判断不出是不是云端问题。
const outboxDetailOpen = ref(false)
const outboxDetailLoading = ref(false)
const outboxItems = ref<LocalOutboxPendingItem[]>([])
const outboxItemsError = ref('')

async function loadOutboxItems() {
  outboxDetailLoading.value = true
  outboxItemsError.value = ''
  try {
    // 带 include_skipped / include_blocked：跳过与阻塞的行都要能看见、能处理；
    // 阻塞项排最前（它们不会自愈、卡着不放账就对不上），其次失败项
    outboxItems.value = (await getLocalOutboxPending(200, true, true)).sort(
      (a, b) =>
        Number(!!b.blockedReason) - Number(!!a.blockedReason) ||
        Number(b.attempts > 0) - Number(a.attempts > 0) ||
        b.attempts - a.attempts
    )
  } catch (e) {
    outboxItems.value = []
    outboxItemsError.value = (e as Error)?.message || '读取失败'
  } finally {
    outboxDetailLoading.value = false
  }
}

// 跳过：确实无法入账的脏回执不再参与每轮重试（失败计数不再被它们刷高）；
// 恢复：跳错了随时可拉回待补传队列。两者都是单条操作，粒度足够排障用。
const outboxActionBusy = ref('')

async function skipItem(it: LocalOutboxPendingItem) {
  outboxActionBusy.value = it.id
  try {
    await markLocalOutboxSkipped([it.id], '用户在明细里手动跳过')
    ElMessage.success('已跳过：这条回执不再参与补传')
    await loadOutboxItems()
    await refreshOutbox()
  } catch (e) {
    ElMessage.error((e as Error)?.message || '跳过失败')
  } finally {
    outboxActionBusy.value = ''
  }
}

async function unskipItem(it: LocalOutboxPendingItem) {
  outboxActionBusy.value = it.id
  try {
    await unskipLocalOutbox([it.id])
    ElMessage.success('已恢复：回到待补传队列，下一轮补传会带上')
    await loadOutboxItems()
    await refreshOutbox()
  } catch (e) {
    ElMessage.error((e as Error)?.message || '恢复失败')
  } finally {
    outboxActionBusy.value = ''
  }
}

/**
 * 解除阻塞（IF-16）：云端此前以「归属不符」拒收这一批，现在（切回正确账号后）
 * 放回队列再试。解除不等于已入账——仍要等下一轮取批被云端接受；
 * 再被拒会重新置 blocked，不会来回刷失败计数。
 */
async function unblockItem(it: LocalOutboxPendingItem) {
  outboxActionBusy.value = it.id
  try {
    const n = await unblockLocalOutbox([it.id], '用户在明细里手动解除阻塞')
    if (n > 0) {
      ElMessage.success('已解除阻塞：回到待补传队列，下一轮补传会带上')
      // 解除后立刻试一次：用户点这个按钮通常就是因为刚切回正确账号
      if (syncEligible.value) {
        void syncLocalOrderReceiptsToCloud(true)
          .catch((e: unknown) => { ElMessage.warning((e as Error)?.message || '立即补传失败，稍后会自动重试') })
          .finally(() => { void refreshOutbox() })
      }
    } else {
      ElMessage.warning('这条已不在阻塞状态，刷新后重试')
    }
    await loadOutboxItems()
    await refreshOutbox()
  } catch (e) {
    ElMessage.error((e as Error)?.message || '解除阻塞失败')
  } finally {
    outboxActionBusy.value = ''
  }
}

async function openOutboxDetail() {
  outboxDetailOpen.value = true
  await loadOutboxItems()
}

function itemSide(it: LocalOutboxPendingItem): string {
  const side = String(it.payload.side || '')
  return side === 'buy' ? '买入' : side === 'sell' ? '卖出' : side || '—'
}

function itemSymbol(it: LocalOutboxPendingItem): string {
  return String(it.payload.symbol || '—')
}

function itemQty(it: LocalOutboxPendingItem): string {
  const qty = Number(it.payload.qty ?? 0)
  return Number.isFinite(qty) && qty > 0 ? String(qty) : '—'
}

function itemEvent(it: LocalOutboxPendingItem): string {
  return it.eventType === 'order_cancelled' ? '撤单' : '下单'
}

function failedRowClass({ row }: { row: LocalOutboxPendingItem }): string {
  if (row.blockedReason) return 'outbox-row-blocked'
  if (row.skipReason) return 'outbox-row-skipped'
  return row.attempts > 0 ? 'outbox-row-failed' : ''
}

// ---------------- 同步冲突（P4 / F07）：可见、可解释、必须显式裁决 ----------------
// 冲突不是异常，是同步的正常组成部分；系统绝不自动以某一端为准（C-07）。
// 交易/建议类不给"使用云端"——那等于把执行态改回未执行（6.2.7.3）。
const conflicts = ref<LocalSyncConflict[]>([])
const conflictsError = ref('')
const conflictsOpen = ref(false)
const conflictBusy = ref('')
const streamsRefreshError = ref('')

const CONFLICT_KIND_TEXT: Record<string, string> = {
  version: '版本冲突：云端与本地修订号不一致',
  content: '内容冲突：两端都改过这一条',
  delete: '删除冲突：云端已删、本地还有未上云的改动'
}

function conflictKindText(kind: string): string {
  return CONFLICT_KIND_TEXT[kind] || kind
}

function conflictActions(cf: LocalSyncConflict): LocalSyncResolution[] {
  if (cf.table_name === 'advice') return ['keep_local', 'save_as_copy']
  if (cf.table_name === 'strategy') return ['keep_local', 'use_cloud']
  return ['keep_local']
}

function conflictDiff(cf: LocalSyncConflict): string {
  const local = cf.local_payload || {}
  const cloud = cf.cloud_payload || {}
  const keys = ['status', 'name', 'rev', 'qty', 'price_ref']
  const parts = keys
    .filter((k) => k in local || k in cloud)
    .map((k) => `${k}：本机 ${String(local[k] ?? '—')} / 云端 ${String(cloud[k] ?? '—')}`)
  return parts.length ? parts.join('；') : '两端快照见下方明细'
}

async function loadConflicts() {
  conflictsError.value = ''
  if (!syncEligible.value) {
    conflicts.value = []
    return
  }
  try {
    conflicts.value = await listLocalSyncConflicts()
  } catch (e) {
    conflicts.value = []
    conflictsError.value = (e as Error)?.message || '读取失败'
  }
}

async function pullCloudStreams() {
  streamsRefreshError.value = ''
  try {
    await pullAllStreams()
  } catch (e) {
    streamsRefreshError.value = (e as Error)?.message || '拉取失败'
  }
  await loadConflicts()
}

async function openConflicts() {
  conflictsOpen.value = true
  await loadConflicts()
}

async function doResolve(cf: LocalSyncConflict, resolution: LocalSyncResolution) {
  conflictBusy.value = cf.id
  try {
    const r = await resolveLocalSyncConflict(cf.id, resolution)
    if (!r) {
      ElMessage.error('裁决失败：本机引擎不可达或动作被拒绝')
      return
    }
    const text = resolution === 'keep_local' ? '已保留本地'
      : resolution === 'use_cloud' ? '已使用云端' : '已另存副本'
    ElMessage.success(text)
    await loadConflicts()
    await refreshOutbox()
  } catch (e) {
    ElMessage.error((e as Error)?.message || '裁决失败')
  } finally {
    conflictBusy.value = ''
  }
}

// 顶部模式开关切换时重新取资金快照；先清掉另一边的状态，避免瞬间串数据
watch(() => tradingMode.isLive, () => {
  paper.value = null
  liveAccount.value = null
  liveAccountError.value = ''
  void load()
})

onMounted(() => {
  void load()
  void refreshOutbox()
  // 打开账户列表 = 一次显式拉取（6.2.6 的触发点之一）；冲突随之刷新
  if (syncEligible.value) {
    void pullCloudStreams()
  } else {
    void loadConflicts()
  }
})
</script>

<template>
  <div class="accounts-page">
    <div class="head">
      <div>
        <h2>
          账户管理
          <span class="source" :class="source">{{ sourceLabel }}</span>
        </h2>
        <p class="sub">
          {{
            source === 'server'
              ? '在线模式：这里显示的是服务端资金账户台账，和网页端完全同一套数据——网页端新建/改账户后这里刷新即可见。'
              : '单机模式：账户对应 guling-trader 的账号序号（slot），切换前引擎会检查在飞委托与待确认建议，不通过就不切。'
          }}
        </p>
      </div>
      <div class="head-actions">
        <el-button size="small" :loading="loading" @click="load">刷新</el-button>
        <el-button size="small" type="primary" @click="openCreate">新增账户</el-button>
      </div>
    </div>

    <el-alert
      v-if="fallbackReason"
      type="warning"
      :closable="false"
      show-icon
      :title="`未与服务端同步：${fallbackReason}（当前显示本机数据，网页端的改动在这里看不到）`"
      class="note"
    />
    <el-alert v-if="lastError" type="warning" :closable="false" show-icon :title="lastError" class="note">
      <el-button size="small" plain @click="load">重试</el-button>
    </el-alert>
    <el-alert v-if="paperError" type="warning" :closable="false" show-icon :title="`模拟账户汇总加载失败：${paperError}`" class="note">
      <el-button size="small" plain @click="load">重试</el-button>
    </el-alert>

    <el-alert v-if="outboxStatsError" type="warning" :closable="false" show-icon :title="`单机成交待补传状态读取失败：${outboxStatsError}`" class="note">
      <el-button size="small" plain @click="refreshOutbox">重试</el-button>
    </el-alert>
    <el-alert v-if="streamsRefreshError" type="warning" :closable="false" show-icon :title="`云端数据拉取失败：${streamsRefreshError}（当前列表可能不是最新）`" class="note">
      <el-button size="small" plain @click="pullCloudStreams">重试</el-button>
    </el-alert>
    <el-alert v-if="conflictsError" type="warning" :closable="false" show-icon :title="`同步冲突读取失败：${conflictsError}`" class="note">
      <el-button size="small" plain @click="loadConflicts">重试</el-button>
    </el-alert>
    <el-alert
      v-if="outbox && (outbox.pending > 0 || outbox.failed > 0 || outbox.blocked > 0 || outbox.skipped > 0)"
      class="note"
      :type="outbox.failed > 0 || outbox.blocked > 0 ? 'warning' : 'info'"
      :closable="false"
      show-icon
      :title="outboxTitle"
    >
      <div class="outbox-actions">
        <el-button size="small" plain @click="openOutboxDetail">查看明细</el-button>
        <template v-if="syncEligible">
          <el-button size="small" type="primary" plain :loading="pushing" @click="pushNow">
            立即补传
          </el-button>
          <span class="outbox-hint">进入在线登录态后每 3 分钟也会自动补传；Java 侧按委托号幂等，不会重复入账</span>
        </template>
        <span v-else class="outbox-hint">切换到在线模式并登录后，这些成交会自动补传进云端账本</span>
      </div>
    </el-alert>

    <el-alert
      v-if="conflicts.length > 0"
      class="note"
      type="warning"
      :closable="false"
      show-icon
      :title="`${conflicts.length} 条同步冲突待裁决：云端与本机都改过同一份数据，系统不会自动选一边`"
    >
      <div class="outbox-actions">
        <el-button size="small" type="primary" plain @click="openConflicts">逐条裁决</el-button>
        <span class="outbox-hint">保留本地 = 把本机版本再推一次；使用云端 / 另存副本按数据域给出</span>
      </div>
    </el-alert>

    <el-dialog v-model="conflictsOpen" title="同步冲突" width="760px">
      <el-alert v-if="conflictsError" type="error" :closable="false" show-icon :title="`同步冲突读取失败：${conflictsError}`">
        <el-button size="small" plain @click="loadConflicts">重试</el-button>
      </el-alert>
      <div v-else-if="!conflicts.length" class="empty">当前归属内没有未解决的冲突</div>
      <div v-for="cf in conflicts" :key="cf.id" class="conflict-item">
        <div class="conflict-head">
          <b>{{ cf.table_name }} · {{ cf.row_id }}</b>
          <span class="conflict-kind">{{ conflictKindText(cf.kind) }}</span>
        </div>
        <div class="conflict-diff">{{ conflictDiff(cf) }}</div>
        <div class="conflict-meta">
          本机 rev {{ cf.local_rev }} · 云端 rev {{ cf.cloud_rev }} · 发现于 {{ cf.created_at }}
        </div>
        <div class="outbox-actions">
          <el-button
            v-for="act in conflictActions(cf)"
            :key="act"
            size="small"
            :type="act === 'keep_local' ? 'primary' : 'default'"
            plain
            :loading="conflictBusy === cf.id"
            @click="doResolve(cf, act)"
          >
            {{ act === 'keep_local' ? '保留本地' : act === 'use_cloud' ? '使用云端' : '另存副本' }}
          </el-button>
        </div>
      </div>
      <template #footer>
        <el-button size="small" @click="conflictsOpen = false">关闭</el-button>
      </template>
    </el-dialog>

    <el-alert
      v-if="source === 'server'"
      class="note"
      :type="reconcileError ? 'error' : reconcileWarn > 0 ? 'warning' : 'info'"
      :closable="false"
      show-icon
      :title="reconcileTitle"
    >
      <div class="outbox-actions">
        <el-button size="small" type="primary" plain :loading="reconcileBusy" @click="runReconcile">
          今日对账
        </el-button>
        <el-button v-if="reconcileError" size="small" plain @click="refreshReconcile(false)">
          重试读取
        </el-button>
        <el-button size="small" plain :disabled="!reconcileDiffs.length" @click="reconcileOpen = true">
          查看差异（{{ reconcileDiffs.length }}）
        </el-button>
        <span class="outbox-hint">对账只提示不自动改数：资金/持仓以撮合发生地为准，这里查的是漏账与勾稽不平</span>
      </div>
    </el-alert>

    <section v-if="source !== 'server'" class="panel current-panel">
      <div class="panel-head">
        <span class="panel-title">当前账户</span>
        <span v-if="localCurrent" class="badge" :class="{ off: !localCurrent.enabled }">
          {{ localCurrent.enabled ? '已启用' : '已停用' }}
        </span>
      </div>
      <div v-if="localCurrent" class="current-body">
        <div class="field"><label>名称</label><b>{{ localCurrent.name || '未命名' }}</b></div>
        <div class="field"><label>券商</label><b>{{ localCurrent.broker || '未填' }}</b></div>
        <div class="field"><label>账号</label><b>{{ localCurrent.account_no || '未填' }}</b></div>
        <div class="field"><label>账号序号</label><b>slot {{ localCurrent.slot }}</b></div>
        <div class="field"><label>账户分配额度</label><b>{{ money(localCurrent.capital ?? 0) }}</b></div>
      </div>
      <div v-else class="empty">{{ currentEmptyText }}</div>
    </section>

    <section v-if="source !== 'server' && tradingMode.isLive" class="panel live-panel">
      <div class="panel-head">
        <span class="panel-title">实盘资金同步（{{ channelLabelText(liveChannelCode) }}）</span>
        <span class="panel-note">
          {{ liveAccount?.account?.loggedIn === true ? '已登录，只读回查' : '未登录：在同花顺交易端登录真实账户后点刷新' }}
        </span>
        <el-button size="small" :loading="liveAccountLoading" @click="loadLiveAccount">刷新</el-button>
      </div>

      <div v-if="liveAccountError" class="empty">{{ liveAccountError }}</div>
      <template v-else-if="liveAccount?.ok && liveAccount.account">
        <div class="live-grid">
          <div v-for="f in LIVE_MONEY_FIELDS" :key="f.key" class="field">
            <label>{{ f.label }}</label>
            <b
              :class="{
                'money-up': (f.key === 'dayProfit' || f.key === 'totalProfit') && (liveAccount.account[f.key] ?? 0) > 0,
                'money-down': (f.key === 'dayProfit' || f.key === 'totalProfit') && (liveAccount.account[f.key] ?? 0) < 0,
              }"
            >
              {{ fmtMoney(liveAccount.account[f.key]) }}
            </b>
          </div>
        </div>
        <div class="live-meta">
          <span>{{ liveAccount.account.accountName || '券商账户' }}</span>
          <span>持仓 {{ liveAccount.account.positionRowCount ?? 0 }} 笔</span>
          <span>同步于 {{ fmtSyncTime() }}</span>
        </div>
        <div v-if="liveAccount.account.partial" class="hint">
          部分字段券商未提供（{{ (liveAccount.account.missingFields || []).join('、') || '见 warnings' }}），以上仅显示已取到的
        </div>
        <div v-if="(liveAccount.account.warnings || []).length" class="hint warn">
          {{ (liveAccount.account.warnings || []).join('；') }}
        </div>
      </template>
      <div v-else-if="liveAccount && !liveAccount.ok" class="empty">
        {{ liveAccount.message || `${channelLabelText(liveChannelCode)}不可用，无法回查资金` }}
      </div>
      <div v-else class="empty" v-loading="liveAccountLoading">正在读取券商资金快照…</div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">{{ source === 'server' ? '资金账户台账' : '账户列表' }}（{{ rows.length }}）</span>
        <span class="panel-note">
          <template v-if="source === 'server'">
            服务端台账：SIM=模拟 / LIVE=实盘，资金字段由服务端记账
            <template v-if="claimResult">
              · 本机账户已认领 {{ claimResult.claimed }} 个
              <template v-if="claimResult.failed">（{{ claimResult.failed }} 个失败）</template>
              <template v-if="claimResult.skipped">，{{ claimResult.skipped }} 个缺券商账号跳过</template>
            </template>
            <span v-if="claimError" class="claim-error"> · 本机账户认领失败：{{ claimError }}</span>
            <el-button
              v-if="userStore.isPersonalMode"
              size="small"
              link
              type="primary"
              :loading="claimBusy"
              @click="claimLocalAccountsToLedger"
            >
              {{ claimBusy ? '认领中' : '重新认领本机账户' }}
            </el-button>
          </template>
          <template v-else>同一策略 + 账户只能跑一个运行实例</template>
        </span>
      </div>

      <el-table v-if="source === 'server'" :data="rows" v-loading="loading" size="small">
        <template #empty>
          <div class="acct-empty">
            <p>{{ emptyCopy.text }}</p>
            <div class="acct-empty-actions">
              <el-button
                v-for="a in emptyCopy.actions"
                :key="a.key"
                size="small"
                type="primary"
                plain
                @click="onEmptyAction(a.key)"
              >
                {{ a.label }}
              </el-button>
            </div>
          </div>
        </template>
        <!-- 窄窗口下 10 列必然溢出、把金额压到固定操作列底下：按宽度收起 ID/通道/账号/本机执行 -->
        <el-table-column v-if="!narrow" prop="id" label="ID" width="70" />
        <el-table-column label="名称" :min-width="narrow ? 104 : 150" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="acct-name">{{ row.name }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="accountType" :width="narrow ? 70 : 80" label="类型" />
        <el-table-column v-if="!narrow" prop="broker" label="通道" width="110" />
        <el-table-column v-if="!narrow" prop="accountNo" label="账号" min-width="120" show-overflow-tooltip />
        <el-table-column v-if="!narrow" label="本机执行" width="100">
          <template #default="{ row }">
            <span v-if="row.localSlot" class="slot-link">slot {{ row.localSlot }}</span>
            <span v-else class="muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="可用资金" :width="narrow ? 112 : 130">
          <template #default="{ row }">{{ money(row.cash) }}</template>
        </el-table-column>
        <el-table-column label="总资产" :width="narrow ? 112 : 130">
          <template #default="{ row }">{{ money(row.total) }}</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" :width="narrow ? 72 : 90" />
        <el-table-column label="操作" :width="narrow ? 152 : 190" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button size="small" type="primary" plain @click="openEdit(row as AcctRow)">
                编辑
              </el-button>
              <el-button
                size="small"
                type="danger"
                plain
                :disabled="!row.active"
                @click="remove(row as AcctRow)"
              >
                销户
              </el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <el-table v-else :data="rows" v-loading="loading" size="small">
        <template #empty>
          <div class="acct-empty">
            <p>{{ emptyCopy.text }}</p>
            <div class="acct-empty-actions">
              <el-button
                v-for="a in emptyCopy.actions"
                :key="a.key"
                size="small"
                type="primary"
                plain
                @click="onEmptyAction(a.key)"
              >
                {{ a.label }}
              </el-button>
            </div>
          </div>
        </template>
        <el-table-column prop="slot" label="序号" width="70" />
        <el-table-column label="名称" min-width="140">
          <template #default="{ row }">
            <span class="acct-name">{{ row.name }}</span>
            <el-tag v-if="row.slot === state?.current_slot" size="small" type="success" effect="plain" class="cur-tag">
              当前
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="broker" label="券商" width="110" />
        <el-table-column prop="accountNo" label="账号" min-width="140" show-overflow-tooltip />
        <el-table-column label="账户分配额度" width="130">
          <template #default="{ row }">{{ money(row.capital) }}</template>
        </el-table-column>
        <el-table-column v-if="!narrow" label="费率" width="230" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="acct-fee">
              佣金万{{ Number(row.commissionRate * 10000).toFixed(2) }} / 最低 {{ money(row.minCommission) }}
              · 印花万{{ Number(row.stampDutyRate * 10000).toFixed(2) }}
              · 过户万{{ Number(row.transferFeeRate * 10000).toFixed(4) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="启用" width="90">
          <template #default="{ row }">
            <el-switch
              :model-value="row.active"
              size="small"
              @change="(v: string | number | boolean) => toggleEnabled(row as AcctRow, Boolean(v))"
            />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="270" fixed="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button
                size="small"
                type="primary"
                plain
                :disabled="row.slot === state?.current_slot || !row.active"
                :loading="switching === row.slot"
                @click="doSwitch(row as AcctRow)"
              >
                切到该账户
              </el-button>
              <el-button size="small" plain @click="openEdit(row as AcctRow)">编辑</el-button>
              <el-button size="small" type="danger" plain @click="remove(row as AcctRow)">
                删除
              </el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <section v-if="source === 'server'" class="panel">
      <div class="panel-head">
        <span class="panel-title">服务端资金汇总（{{ rows.length }} 个账户）</span>
        <span class="panel-note">已销户的账户不计入；数字来自服务端台账，网页端看到的是同一份</span>
      </div>
      <div class="money-grid">
        <div class="money-item"><label>初始资金</label><b>{{ money(serverTotals.initial) }}</b></div>
        <div class="money-item"><label>可用资金</label><b>{{ money(serverTotals.cash) }}</b></div>
        <div class="money-item"><label>持仓市值</label><b>{{ money(serverTotals.marketValue) }}</b></div>
        <div class="money-item"><label>总资产</label><b>{{ money(serverTotals.total) }}</b></div>
        <div class="money-item"><label>已实现盈亏</label><b>{{ money(serverTotals.realized) }}</b></div>
      </div>
    </section>

    <section v-else-if="!tradingMode.isLive" class="panel">
      <div class="panel-head">
        <span class="panel-title">本机资金（模拟盘账本）</span>
        <span class="panel-note">按成本价，不含实时市值；实盘资金以交易通道返回为准</span>
      </div>
      <div class="money-grid">
        <div class="money-item"><label>初始资金</label><b>{{ money(paper?.initial_cash) }}</b></div>
        <div class="money-item"><label>模拟盘现金</label><b>{{ money(paper?.cash) }}</b></div>
        <div class="money-item"><label>持仓只数</label><b>{{ positionCount }}</b></div>
        <div class="money-item"><label>成交笔数</label><b>{{ paper?.trades ?? '—' }}</b></div>
        <div class="money-item"><label>交易日</label><b>{{ paper?.trading_days ?? '—' }}</b></div>
      </div>
    </section>

    <p class="foot-note">
      <template v-if="source === 'server'">
        在线模式的数据来源是服务端 <code>/quant/account</code>，与网页端同一套接口与同一张台账表；新增/编辑/销户都直接写服务端，不会在本机另记一份。
      </template>
      <template v-else>
        单机模式的账户是"本机侧的元数据"，真正的资金与持仓由 KKTrade 本机交易网关返回；通道是否就绪请到「渠道管理」查看。
      </template>
    </p>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑账户' : '新增账户'" width="480px" @opened="formRef?.clearValidate()">
      <el-form ref="formRef" :model="form" :rules="formRules" label-width="104px">
        <el-form-item v-if="source !== 'server'" label="账号序号">
          <el-input-number v-model="form.slot" :min="1" :max="99" :disabled="editing" />
          <span class="hint">对应 guling-trader 的账号序号，添加后不可改</span>
        </el-form-item>
        <el-form-item label="名称" prop="name">
          <el-input v-model="form.name" placeholder="例如：主账户 / 打新账户" maxlength="32" />
        </el-form-item>
        <el-form-item :label="source === 'server' ? '通道' : '券商'">
          <el-input v-model="form.broker" placeholder="例如：relay / ths（同花顺）" maxlength="32" />
        </el-form-item>
        <el-form-item v-if="source === 'server' && !editing" label="账户类型">
          <el-radio-group v-model="form.accountType">
            <el-radio-button label="SIM">模拟</el-radio-button>
            <el-radio-button label="LIVE">实盘</el-radio-button>
          </el-radio-group>
          <span class="hint">LIVE 账户仅做手工台账维护，实盘下单仍需通道就绪</span>
        </el-form-item>
        <el-form-item v-if="source === 'server' && !editing" label="初始资金">
          <el-input-number v-model="form.initialCapital" :min="0" :step="100000" />
        </el-form-item>
        <el-form-item v-if="source !== 'server'" label="账户分配额度">
          <el-input-number v-model="form.capital" :min="0" :step="10000" controls-position="right" />
          <span class="hint">该账户可用的运行额度；启动策略时默认带出，可在启动弹窗里改</span>
        </el-form-item>
        <el-form-item v-if="source !== 'server'" label="资金账号">
          <el-input v-model="form.account_no" placeholder="券商资金账号（可留空）" maxlength="64" />
        </el-form-item>
        <template v-if="source !== 'server'">
          <el-form-item label="佣金费率">
            <el-input-number v-model="form.commissionWan" :min="0" :max="100" :step="0.1" :precision="4" />
            <span class="hint">万分之；例如 3 = 万三</span>
          </el-form-item>
          <el-form-item label="最低佣金">
            <el-input-number v-model="form.minCommission" :min="0" :max="100" :step="1" :precision="2" />
            <span class="hint">元/笔；不足按最低收</span>
          </el-form-item>
          <el-form-item label="印花税">
            <el-input-number v-model="form.stampWan" :min="0" :max="100" :step="0.1" :precision="4" />
            <span class="hint">万分之，仅卖出；当前 A 股为万 5</span>
          </el-form-item>
          <el-form-item label="过户费">
            <el-input-number v-model="form.transferWan" :min="0" :max="100" :step="0.1" :precision="4" />
            <span class="hint">万分之，买卖双边</span>
          </el-form-item>
        </template>
        <el-form-item :label="source === 'server' ? '启用' : '启用'">
          <el-switch v-model="form.enabled" />
          <span class="hint">{{ source === 'server' ? '关闭 = 状态置 FROZEN' : '停用后不可切换为当前账户' }}</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submit">保存</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="outboxDetailOpen" title="待补传的单机成交" size="960px">
      <p class="outbox-drawer-note">
        这些成交只在本机账本里，尚未进云端账本。红底行表示此前补传失败过（原因看「最近错误」）；
        下一轮自动补传会用同一份回执重试，Java 侧按委托号幂等，不会重复入账。
        橙底行表示「已阻塞」：云端以归属不符拒收，自动补传已停、只能人工解除——
        先切回正确的在线账号，再点「解除」，否则再试还会被拒。
        确实无法入账的脏回执可「跳过」（灰底，不再重试），跳错可随时「恢复」。
      </p>
      <el-alert v-if="outboxItemsError" type="error" :closable="false" show-icon :title="`待补传明细读取失败：${outboxItemsError}`" style="margin-bottom: 12px">
        <el-button size="small" plain @click="loadOutboxItems">重试</el-button>
      </el-alert>
      <el-table
        v-loading="outboxDetailLoading"
        :data="outboxItems"
        size="small"
        :empty-text="outboxItemsError ? '待补传明细读取失败' : '没有待补传的成交'"
        :row-class-name="failedRowClass"
      >
        <el-table-column label="委托号" min-width="150" show-overflow-tooltip>
          <template #default="{ row }"><code class="outbox-coid">{{ row.clientOrderId || '—' }}</code></template>
        </el-table-column>
        <el-table-column label="事件" width="70">
          <template #default="{ row }">{{ itemEvent(row as LocalOutboxPendingItem) }}</template>
        </el-table-column>
        <el-table-column label="标的" width="90">
          <template #default="{ row }">{{ itemSymbol(row as LocalOutboxPendingItem) }}</template>
        </el-table-column>
        <el-table-column label="方向" width="70">
          <template #default="{ row }">{{ itemSide(row as LocalOutboxPendingItem) }}</template>
        </el-table-column>
        <el-table-column label="数量" width="80">
          <template #default="{ row }">{{ itemQty(row as LocalOutboxPendingItem) }}</template>
        </el-table-column>
        <el-table-column prop="channel" label="通道" width="80" />
        <el-table-column prop="attempts" label="尝试" width="60" />
        <el-table-column label="下次重试" width="150">
          <template #default="{ row }">{{ row.skipReason ? '已跳过' : (row.blockedReason ? '不会自动重试' : (row.nextRetryAt || '下一轮')) }}</template>
        </el-table-column>
        <el-table-column label="最近错误" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.skipReason || row.blockedReason || row.lastError || '—' }}</template>
        </el-table-column>
        <el-table-column prop="createdAt" label="产生时间" width="150" />
        <el-table-column label="操作" width="80" fixed="right">
          <template #default="{ row }">
            <el-button
              v-if="row.blockedReason"
              type="warning"
              link
              size="small"
              :loading="outboxActionBusy === row.id"
              @click="unblockItem(row as LocalOutboxPendingItem)"
            >解除</el-button>
            <el-button
              v-else-if="row.skipReason"
              type="primary"
              link
              size="small"
              :loading="outboxActionBusy === row.id"
              @click="unskipItem(row as LocalOutboxPendingItem)"
            >恢复</el-button>
            <el-button
              v-else
              type="warning"
              link
              size="small"
              :loading="outboxActionBusy === row.id"
              @click="skipItem(row as LocalOutboxPendingItem)"
            >跳过</el-button>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="outboxDetailOpen = false">关闭</el-button>
        <el-button v-if="syncEligible" type="primary" :loading="pushing" @click="pushNow">立即补传</el-button>
      </template>
    </el-drawer>

    <!-- P1 对账差异：只展示与确认，不提供任何"一键修正"入口 -->
    <el-dialog v-model="reconcileOpen" title="日终对账差异" width="820px">
      <p class="outbox-drawer-note">
        WARN 是需要处理的（漏成交记录、台账勾稽不平）；INFO 只是记录（例如当日流水未归到账户）。
        确认后不再列出；同一问题明细再次变化会自动重开。对账不会改任何金额或状态。
      </p>
      <el-table :data="reconcileDiffs" size="small" empty-text="没有待确认的对账差异" max-height="420">
        <el-table-column prop="checkType" label="类型" width="150" />
        <el-table-column label="级别" width="70">
          <template #default="{ row }">
            <span :class="['reconcile-sev', (row.severity || '').toLowerCase()]">{{ row.severity }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="refId" label="对象" width="140" show-overflow-tooltip />
        <el-table-column prop="symbol" label="标的" width="90" />
        <el-table-column prop="detail" label="说明" min-width="320" show-overflow-tooltip />
        <el-table-column label="操作" width="90" fixed="right">
          <template #default="{ row }">
            <el-button size="small" link type="primary" @click="ackDiff(row as ReconcileDiff)">已知晓</el-button>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <span class="outbox-hint">
          最近一次对账：{{ reconcileResult?.tradeDate || '—' }}
        </span>
        <el-button @click="reconcileOpen = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.accounts-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px;
  height: 100%;
  overflow: auto;
}

/* 限高 + 纵向滚动页的通用防压缩：子项保持自身高度，内容再多也走页面滚动，
   避免 el-alert 被 flex 收缩成 16px（只剩一个图标）。 */
.accounts-page > * {
  flex: 0 0 auto;
}

.head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;

  h2 {
    margin: 0 0 4px;
    font-size: var(--kk-font-size-xl);
  }

  .sub {
    margin: 0;
    color: var(--el-text-color-secondary);
    font-size: var(--kk-font-size-sm);
    max-width: 760px;
    line-height: 1.6;
  }
}

/* 数据源标签：在线读服务端、单机读本机、在线降级都要一眼看出，避免"以为已同步" */
.source {
  margin-left: 8px;
  padding: 1px 8px;
  border-radius: var(--kk-radius-card-sm);
  font-size: var(--kk-font-size-xs);
  font-weight: 500;
  vertical-align: 2px;
  color: var(--el-color-info);
  border: 1px solid var(--el-border-color);

  &.server {
    color: var(--el-color-success);
    border-color: var(--el-color-success-light-5);
  }

  &.fallback {
    color: var(--el-color-warning);
    border-color: var(--el-color-warning-light-5);
  }
}

.head-actions {
  display: flex;
  gap: 8px;
}

.note {
  margin-bottom: 4px;
}

.outbox-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 2px;
}

.outbox-hint {
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
}

/* 冲突条目：一条一段，动作紧跟说明，避免"点了不知道后果" */
.conflict-item {
  border: 1px solid var(--el-border-color-light);
  border-radius: var(--kk-radius-control);
  padding: 10px 12px;
  margin-bottom: 10px;
}

.conflict-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.conflict-kind {
  font-size: var(--kk-font-size-sm);
  color: var(--el-color-warning);
}

.conflict-diff {
  margin-top: 6px;
  font-size: var(--kk-font-size-body);
  line-height: 1.6;
}

.conflict-meta {
  margin-top: 4px;
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
}

/* 操作列：并排按钮不带间距时容易误触，统一用 flex + gap */
.row-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.outbox-drawer-note {
  margin: 0 0 10px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--el-text-color-secondary);
}

.outbox-coid {
  font-family: var(--el-font-family-mono, monospace);
  font-size: var(--kk-font-size-sm);
}

/* 失败过的行给底色：排障时一眼能挑出"重试过还是没成功"的那几笔；
   跳过的行整体灰化：它们不会出现在任何待补传计数里，只是留在这份明细里可恢复 */
:deep(.el-table .outbox-row-failed > td) {
  background: var(--el-color-warning-light-9);
}

/* 已阻塞：比失败更重，用 danger 底色——它不会自愈，放着不管账本就永远不齐 */
:deep(.el-table .outbox-row-blocked > td) {
  background: var(--el-color-danger-light-9);
}

:deep(.el-table .outbox-row-skipped > td) {
  background: var(--el-fill-color-light);
  color: var(--el-text-color-secondary);
}

.panel {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-lg);
  padding: 12px 14px;
}

.panel-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.panel-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.panel-note {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex-wrap: wrap;

  .claim-error {
    color: var(--el-color-danger);
  }
}

/* P0-2 本机 slot 是云端账户的执行句柄，用低饱和标记，避免和金额抢注意力 */
.slot-link {
  font-size: var(--kk-font-size-xs);
  padding: 1px 7px;
  border-radius: var(--kk-radius-sm);
  color: var(--el-color-primary);
  border: 1px solid var(--el-color-primary-light-7);
  background: var(--el-color-primary-light-9);
}

.muted {
  color: var(--kk-text-faint);
}

.reconcile-sev {
  font-size: var(--kk-font-size-xs);
  padding: 1px 7px;
  border-radius: var(--kk-radius-sm);
  color: var(--el-color-info);
  border: 1px solid var(--el-border-color);

  &.warn {
    color: var(--el-color-warning);
    border-color: var(--el-color-warning-light-5);
  }
}

.badge {
  font-size: var(--kk-font-size-xs);
  padding: 1px 8px;
  border-radius: var(--kk-radius-card-sm);
  color: var(--el-color-success);
  border: 1px solid var(--el-color-success-light-5);

  &.off {
    color: var(--el-color-info);
    border-color: var(--el-border-color);
  }
}

.current-body {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 10px;
}

.live-panel .live-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}

.live-panel .live-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  margin-top: 10px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-faint);
}

.live-panel .money-up {
  color: var(--kk-finance-up);
}

.live-panel .money-down {
  color: var(--kk-finance-down);
}

.live-panel .hint {
  margin-top: 8px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
}

.live-panel .hint.warn {
  color: var(--el-color-warning);
}

.field,
.money-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--kk-radius-sm);

  label {
    font-size: var(--kk-font-size-xs);
    color: var(--kk-text-faint);
  }

  b {
    font-size: var(--kk-font-size-base);
    color: var(--kk-text-primary);
  }
}

.empty {
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-body);
  padding: 8px 0;
}

/* 表格空态：一句话说清「为什么空 + 数据在哪」+ 就地出口，不做成一整片灰字 */
.acct-empty {
  padding: 18px 8px;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-body);
  p { margin: 0 0 10px; }
}
.acct-empty-actions {
  display: flex;
  gap: 8px;
  justify-content: center;
}

.acct-name {
  margin-right: 6px;
}

.acct-fee {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  white-space: nowrap;
}

.cur-tag {
  margin-left: 2px;
}

.money-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 10px;
}

.foot-note {
  margin: 0;
  color: var(--kk-text-faint);
  font-size: var(--kk-font-size-xs);
  line-height: 1.7;
}

.hint {
  margin-left: 8px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
}
</style>


