import { ref, reactive, computed, type Ref, type ComputedRef } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getStrategyList, startInstance, getRelayConfigStatus,
  type QuantStrategy, type RelayConfigStatus,
} from '@/api/modules/quant'
import { userRelayApi } from '@/api/modules/user-relay'
import { getLocalPaperCanGoLive } from '@/api/modules/local'
import { unwrapApi } from '@/utils/api-response'
import { notifyOpFailure, type InstanceItemLike } from './useInstanceOps'

/** 实盘实例配额上限 */
export const INSTANCE_QUOTA_LIMIT = 10

export interface StartDialogState {
  configStatus: RelayConfigStatus | null
  statusLoading: boolean
  canStart: boolean
  quotaExceeded: boolean
  duplicateInstance: boolean
  /** 闸门 5 四项绑定参数是否齐备 */
  bindingIncomplete: boolean
  /** 当前选中的执行通道（Java 注册名 relay / quantdesk-kktrade），由启动对话框写入 */
  channel: string
  /** 该通道的按通道校验是否全部通过（无 error 项），由启动对话框写入 */
  channelReady: boolean
  /** 转实盘门槛未达标原因；非空即阻断启动（fail-closed） */
  gateBlockers: string[]
  /** 门槛判定是否仍在加载 */
  gateLoading: boolean
}

export interface StartForm {
  strategyId: number | undefined
  accountId: string
  initialCapital: number
  remark: string
  /** 交易渠道（券商）凭证 ID：启动时选定，落库到实例供下单链路选 BrokerAdapter */
  brokerCredentialId?: number
  /** 交易渠道（券商）名称：缓存自凭证对应的 BrokerAdapter 名称（如 relay） */
  brokerName?: string
  /** 闸门 5 本机绑定：券商标识 */
  broker?: string
  /** 闸门 5 本机绑定：资金账号 */
  accountNo?: string
  /** 闸门 5 本机绑定：槽位 */
  slot?: string
  /** 闸门 5 本机绑定：本地设备密钥生成的绑定指纹 */
  accountBindingId?: string
}

export interface UseStartDialogReturn {
  showStartDialog: Ref<boolean>
  startingNew: Ref<boolean>
  startForm: StartForm
  startDialog: StartDialogState
  publishedStrategies: Ref<QuantStrategy[]>
  publishedStrategiesError: Ref<string>
  selectedStrategyVersion: ComputedRef<string>
  relayAccounts: Ref<any[]>
  relayAccountsLoading: Ref<boolean>
  relayAccountsError: Ref<string>
  configStatusError: Ref<string>
  showConfirmDialog: Ref<boolean>
  confirmTarget: Ref<InstanceItemLike | null>
  INSTANCE_QUOTA_LIMIT: number
  recomputeStartDialogCanStart: () => void
  loadStartDialogConfigStatus: () => Promise<void>
  loadLiveGate: () => Promise<void>
  onStartDialogOpen: () => void
  loadRelayAccounts: () => Promise<void>
  loadPublishedStrategies: () => Promise<void>
  onStrategyChange: () => void
  handleStartNew: () => Promise<void>
  confirmStart: () => Promise<void>
}

/**
 * 启动实例对话框：管理已发布策略列表、 guling 中继账户设备列表、
 * Java 侧 guling 中继配置就绪快照，以及 canStart 计算 / 配额 / 重复实例校验。
 */
export function useStartDialog(ctx: {
  instances: { value: InstanceItemLike[] }
  startingIds: Set<string>
  loadInstances: () => Promise<void>
}): UseStartDialogReturn {
  const showStartDialog = ref(false)
  const startingNew = ref(false)

  const startForm = reactive<StartForm>({
    strategyId: undefined,
    accountId: '',
    initialCapital: 100000,
    remark: '',
    brokerCredentialId: undefined,
    brokerName: '',
    broker: '',
    accountNo: '',
    slot: '',
    accountBindingId: '',
  })

  const startDialog = reactive<StartDialogState>({
    configStatus: null,
    statusLoading: false,
    canStart: false,
    quotaExceeded: false,
    duplicateInstance: false,
    bindingIncomplete: true,
    channel: 'relay',
    channelReady: false,
    // fail-closed：门槛没校验出结论前不允许启动
    gateBlockers: ['转实盘门槛尚未校验'],
    gateLoading: false,
  })

  const publishedStrategies = ref<QuantStrategy[]>([])
  const publishedStrategiesError = ref('')
  const selectedStrategyVersion = computed(() =>
    publishedStrategies.value.find(s => s.strategyId === startForm.strategyId)?.currentVersion ?? ''
  )

  // guling 中继账户（设备）列表：用于"交易账户"下拉框
  const relayAccounts = ref<any[]>([])
  const relayAccountsLoading = ref(false)
  const relayAccountsError = ref('')
  const configStatusError = ref('')

  function errMsgOf(e: unknown, fallback: string): string {
    const err = e as { response?: { data?: { msg?: string } }; message?: string } | null
    return err?.response?.data?.msg || err?.message || fallback
  }

  const showConfirmDialog = ref(false)
  const confirmTarget = ref<InstanceItemLike | null>(null)

  function recomputeStartDialogCanStart() {
    const s = startDialog.configStatus
    // 按选中通道判定：guling 中继沿用原有 4 条件；直连通道用对话框写回的按通道结果
    // （FQGate 要看通道注册/引擎可达/令牌/PreGate/allow_live/合约闸门，不能套中继口径）
    const channel = (startDialog.channel || 'relay').trim() || 'relay'
    // 客户端必须登录后才能用于实盘：设备列表已加载时按本人可见的在线数判定，
    // 未加载（空）时回退中继全局计数；后端体检仍会兜底。
    const ownDevicesLoaded = relayAccounts.value.length > 0
    const ownOnline = relayAccounts.value.filter((a) => a.connected === true).length
    const onlineDevices = ownDevicesLoaded ? ownOnline : (s?.devicesConnected ?? 0)
    const relayReady = !!s && s.apiKeyConfigured && s.deviceIdConfigured && s.adminReachable && onlineDevices > 0
    // 中继快照拉取失败不应连带锁死直连通道的启动门禁，故这里不整体 early-return
    const selectedReady = channel === 'relay' ? relayReady : startDialog.channelReady
    startDialog.bindingIncomplete = ![
      startForm.broker,
      startForm.accountNo,
      startForm.slot,
      startForm.accountBindingId,
    ].every(v => typeof v === 'string' && v.trim().length > 0)
    const activeCount = ctx.instances.value.filter(i => i.status === 'RUNNING' || i.status === 'INIT' || i.status === 'PAUSED').length
    startDialog.quotaExceeded = activeCount >= INSTANCE_QUOTA_LIMIT
    startDialog.duplicateInstance = ctx.instances.value.some(i =>
      (i.status === 'RUNNING' || i.status === 'INIT') &&
      i.strategyId === startForm.strategyId &&
      (i.accountId || '') === (startForm.accountId || '')
    )
    startDialog.canStart =
      selectedReady &&
      !startDialog.bindingIncomplete &&
      !startDialog.quotaExceeded &&
      !startDialog.duplicateInstance &&
      // 转实盘门槛：模拟 20 交易日 + 胜率，未达标一律不放行
      startDialog.gateBlockers.length === 0
  }

  /**
   * 转实盘门槛校验（本机零出网）。
   *
   * fail-closed：读取失败时不放行，把原因写进 gateBlockers 直接展示给用户，
   * 而不是当作「没门槛」静默通过。
   */
  async function loadLiveGate() {
    startDialog.gateLoading = true
    try {
      const res = await getLocalPaperCanGoLive({ min_days: 20 })
      const raw = Array.isArray(res['blockers']) ? (res['blockers'] as unknown[]) : []
      const blockers = raw.filter((b): b is string => typeof b === 'string' && !!b)
      if (res['can_go_live'] === true) {
        startDialog.gateBlockers = []
      } else {
        startDialog.gateBlockers = blockers.length ? blockers : ['模拟盘门槛未达标']
      }
    } catch {
      startDialog.gateBlockers = ['读不到转实盘门槛：先确认本机引擎可用，再到模拟盘页推进结算']
    } finally {
      recomputeStartDialogCanStart()
      startDialog.gateLoading = false
    }
  }

  async function loadStartDialogConfigStatus() {
    startDialog.statusLoading = true
    configStatusError.value = ''
    try {
      const res = await getRelayConfigStatus()
      startDialog.configStatus = unwrapApi<RelayConfigStatus>(res)
    } catch (e) {
      startDialog.configStatus = null
      configStatusError.value = errMsgOf(e, '读取失败')
    } finally {
      recomputeStartDialogCanStart()
      startDialog.statusLoading = false
    }
  }

  /** 启动实例对话框打开时：并行拉已发布策略、 guling 中继账户设备列表、Java 侧 guling 中继配置就绪快照 */
  function onStartDialogOpen() {
    loadPublishedStrategies()
    loadRelayAccounts()
    loadStartDialogConfigStatus()
    void loadLiveGate()
  }

  async function loadRelayAccounts() {
    relayAccountsLoading.value = true
    relayAccountsError.value = ''
    try {
      const res = await userRelayApi.listDevices({ pageNum: 1, pageSize: 200 }) as any
      relayAccounts.value = Array.isArray(res) ? res : (res?.devices ?? [])
      // 客户端必须登录（connected=true）后才能被选择使用：已选设备若已离线则清空
      const picked = startForm.accountId
      if (picked && !relayAccounts.value.some((a: any) => a.deviceId === picked && a.connected === true)) {
        startForm.accountId = ''
      }
    } catch (e) {
      relayAccounts.value = []
      relayAccountsError.value = errMsgOf(e, '读取失败')
    } finally {
      relayAccountsLoading.value = false
      // 设备列表加载完成后重算门禁：全部离线时需要立即禁用启动按钮
      recomputeStartDialogCanStart()
    }
  }

  async function loadPublishedStrategies() {
    publishedStrategiesError.value = ''
    try {
      const res = await getStrategyList({ status: 'PUBLISHED', pageSize: 100 })
      if (res.data?.code !== undefined && res.data.code !== 200) {
        throw new Error(res.data.msg || '获取已发布策略失败')
      }
      const data = res.data?.data ?? res.data
      publishedStrategies.value = data?.records ?? []
    } catch (e: unknown) {
      publishedStrategies.value = []
      const anyErr = e as { response?: { data?: { msg?: string } }; message?: string } | null
      publishedStrategiesError.value = anyErr?.response?.data?.msg || anyErr?.message || '读取失败'
    }
  }

  function onStrategyChange() {
    // 版本号自动填充
    recomputeStartDialogCanStart()
  }

  async function handleStartNew() {

    startingNew.value = true
    showStartDialog.value = false
    showConfirmDialog.value = true
    confirmTarget.value = {
      instanceId: '',
      strategyId: startForm.strategyId!,
      strategyName: publishedStrategies.value.find(s => s.strategyId === startForm.strategyId)?.strategyName ?? '',
      version: selectedStrategyVersion.value,
      status: 'INIT',
      accountId: startForm.accountId,
      brokerName: startForm.brokerName,
      initialCapital: startForm.initialCapital,
      positions: [],
    } as InstanceItemLike
    startingNew.value = false
  }

  async function confirmStart() {
    if (!confirmTarget.value) return
    showConfirmDialog.value = false
    ctx.startingIds.add(confirmTarget.value.instanceId || 'new')
    try {
      await startInstance({
        strategyId: startForm.strategyId,
        accountId: startForm.accountId,
        initialCapital: startForm.initialCapital,
        remark: startForm.remark,
        brokerCredentialId: startForm.brokerCredentialId,
        brokerName: startForm.brokerName,
        broker: startForm.broker?.trim(),
        accountNo: startForm.accountNo?.trim(),
        slot: startForm.slot?.trim(),
        accountBindingId: startForm.accountBindingId?.trim(),
      })
      ElMessage.success('实例已启动')
      await ctx.loadInstances()
    } catch (e: unknown) {
      notifyOpFailure('启动', e)
    } finally {
      ctx.startingIds.clear()
    }
  }

  return {
    showStartDialog,
    startingNew,

    startForm,
    startDialog,
    publishedStrategies,
    publishedStrategiesError,
    selectedStrategyVersion,
    relayAccounts,
    relayAccountsLoading,
    relayAccountsError,
    configStatusError,
    showConfirmDialog,
    confirmTarget,
    INSTANCE_QUOTA_LIMIT,
    recomputeStartDialogCanStart,
    loadStartDialogConfigStatus,
    loadLiveGate,
    onStartDialogOpen,
    loadRelayAccounts,
    loadPublishedStrategies,
    onStrategyChange,
    handleStartNew,
    confirmStart,
  }
}