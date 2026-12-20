/**
 * 工作台「待你处理」决策流（B3-4-1d 从 Workbench.vue 抽出，行为不变）。
 *
 * 负责：五要素确认卡派生与缓存、接受/拒绝/改量、PIN 一次性 nonce 弹层、
 * 回执读取与“查询委托”刷新。数据加载仍由父页 `load()` 负责，通过 reload 回调触发。
 */
import { ref, type Ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  LocalApiError,
  decideLocalAdvice,
  getLocalAdviceReceipt,
  getLocalConfirmState,
  reviseLocalAdvice,
  type LocalAdvice,
  type LocalReceipt,
  type LocalTrust,
} from '@/api/modules/local'
import {
  confirmCardView,
  type ConfirmCardAccount,
  type ConfirmCardLimits,
  type ConfirmCardView,
} from '@/utils/confirm-card'

export interface UseAdviceDecisionsOptions {
  trust: Ref<LocalTrust | null>
  confirmLimits: Ref<ConfirmCardLimits | null>
  confirmAccount: Ref<ConfirmCardAccount | null>
  paperSymbols: Ref<Record<string, { qty: number; avg_cost: number | null }>>
  reload: () => Promise<void>
}

export function useAdviceDecisions(options: UseAdviceDecisionsOptions) {
  const { trust, confirmLimits, confirmAccount, paperSymbols, reload } = options

  const decidingId = ref<string | null>(null)
  const rejectingId = ref<string | null>(null)
  const revisingId = ref<string | null>(null)
  const reviseQty = ref<number>(0)
  const revising = ref<string | null>(null)

  const confirmCache = new Map<string, ConfirmCardView>()
  /** 五要素卡：缺字段就降级成「信息不足，无法确认」，不渲染半张卡 */
  function cardView(advice: LocalAdvice): ConfirmCardView {
    const hit = confirmCache.get(advice.id)
    if (hit) return hit
    const created = confirmCardView(advice, {
      account: accountFor(advice.symbol),
      trust: trust.value,
      limits: confirmLimits.value,
    })
    confirmCache.set(advice.id, created)
    return created
  }

  /** 确认按钮为什么不可点：缺字段 / 风控会拒，都写清楚 */
  function confirmDisabledTip(advice: LocalAdvice): string {
    const card = cardView(advice)
    if (!card.ready) return card.note
    if (card.blockers.length) return `风控会拒绝：${card.blockers.join('；')}`
    return '确认后进入执行队列；执行通道离线时只进审计，不会真正提交'
  }

  function accountFor(symbol: string): ConfirmCardAccount | null {
    const base = confirmAccount.value
    if (!base) return null
    const holding = paperSymbols.value[symbol]
    return {
      ...base,
      holding_qty: holding?.qty ?? 0,
      holding_avg_cost: holding?.avg_cost ?? null,
    }
  }

  function errorText(reason: unknown): string {
    return reason instanceof Error ? reason.message : String(reason ?? '未知错误')
  }

  /** 拒绝记录筛选（W2-2）：三个用户原因 + 系统原因（改量作废） */
  const rejectChips: Array<{ label: string; value: string }> = [
    { label: '全部', value: '' },
    { label: '太贵', value: 'too_expensive' },
    { label: '不同意逻辑', value: 'disagree_logic' },
    { label: '已自己买', value: 'already_bought' },
    { label: '改量作废', value: 'qty_adjusted' },
  ]

  /** 切到实盘时清掉决策流残留（数据 ref 由父页 clearSimDataData 清） */
  function clearDecisionState() {
    receipt.value = null
    rejectingId.value = null
    revisingId.value = null
  }

  function invalidateConfirmCache() {
    confirmCache.clear()
  }

  async function decide(
    advice: LocalAdvice,
    decision: 'accept' | 'reject',
    rejectReason?: 'too_expensive' | 'disagree_logic' | 'already_bought'
  ) {
    // accept 不能直连接口：必须先过 PIN + 一次性 nonce（W2-3）
    if (decision === 'accept') {
      await openConfirm(advice, 'accept')
      return
    }
    decidingId.value = advice.id
    try {
      await decideLocalAdvice(advice.id, decision, rejectReason)
      ElMessage.success('已拒绝，原因已记录')
      rejectingId.value = null
      await reload()
    } catch (e) {
      ElMessage.error(errorText(e))
    } finally {
      decidingId.value = null
    }
  }

  /** 确认弹层状态：setup=首次设 PIN，verify=输 PIN */
  const pinDialog = ref({
    visible: false,
    mode: 'verify' as 'setup' | 'verify',
    actionText: '',
    busy: false,
    error: '',
  })
  const pendingConfirm = ref<{ advice: LocalAdvice; kind: 'accept' | 'revise'; qty: number } | null>(null)

  /** 回执卡：确认后拉一次；"查询委托"再拉一次（状态不明时这是唯一允许的动作） */
  const receipt = ref<LocalReceipt | null>(null)
  const receiptBusy = ref(false)

  async function loadReceipt(adviceId: string) {
    receiptBusy.value = true
    try {
      receipt.value = await getLocalAdviceReceipt(adviceId)
    } catch (e) {
      receipt.value = null
      ElMessage.error(errorText(e))
    } finally {
      receiptBusy.value = false
    }
  }

  function refreshReceipt() {
    const id = receipt.value?.advice_id
    if (id) void loadReceipt(id)
  }

  async function openConfirm(advice: LocalAdvice, kind: 'accept' | 'revise', qty = 0) {
    let pinSet = false
    try {
      const state = await getLocalConfirmState()
      pinSet = Boolean(state?.pin_set)
    } catch {
      // 状态读不到不阻塞：直接走 verify，服务端会明确回 pin_not_set，届时再引导设置
      pinSet = true
    }
    pendingConfirm.value = { advice, kind, qty }
    pinDialog.value = {
      visible: true,
      mode: pinSet ? 'verify' : 'setup',
      actionText:
        kind === 'accept'
          ? `${advice.side === 'sell' ? '卖出' : '买入'} ${advice.symbol} · ${advice.qty} 股`
          : `改量为 ${qty} 股（原建议作废）`,
      busy: false,
      error: '',
    }
  }

  async function onConfirmSubmit(payload: { nonce: string; pin: string }) {
    const pending = pendingConfirm.value
    if (!pending) return
    pinDialog.value.busy = true
    pinDialog.value.error = ''
    decidingId.value = pending.advice.id
    try {
      if (pending.kind === 'accept') {
        const accepted = await decideLocalAdvice(pending.advice.id, 'accept', undefined, payload)
        ElMessage.success('PIN 校验通过，已接受，进入执行队列')
        // 回执是"确认之后发生了什么"的唯一入口；拿不到就明说拿不到
        if (accepted?.id) await loadReceipt(accepted.id)
      } else {
        await reviseLocalAdvice(
          pending.advice.id,
          pending.qty,
          pending.advice.stop_loss ?? undefined,
          payload
        )
        ElMessage.success(`已改量为 ${pending.qty} 股：原建议作废，新建议待确认`)
        revisingId.value = null
      }
      pinDialog.value.visible = false
      pendingConfirm.value = null
      await reload()
    } catch (e) {
      // nonce 已在服务端消费：失败后不能拿同一个凭据重试，关掉弹层让用户重来
      pinDialog.value.visible = false
      const code = e instanceof LocalApiError ? e.code : ''
      const tip =
        code === 'pin_wrong' || code === 'pin_locked'
          ? `${errorText(e)}（凭据已作废，请重新点确认）`
          : `${errorText(e)}`
      ElMessage.error(tip)
    } finally {
      pinDialog.value.busy = false
      decidingId.value = null
    }
  }

  function startReject(advice: LocalAdvice) {
    rejectingId.value = rejectingId.value === advice.id ? null : advice.id
    revisingId.value = null
  }

  function startRevise(advice: LocalAdvice) {
    revisingId.value = revisingId.value === advice.id ? null : advice.id
    rejectingId.value = null
    reviseQty.value = advice.qty
  }

  function setReviseQty(v: number | string) {
    reviseQty.value = typeof v === 'number' ? v : Number(v)
  }

  async function submitRevise(advice: LocalAdvice) {
    const qty = Number(reviseQty.value)
    if (!Number.isFinite(qty) || qty <= 0) {
      ElMessage.error('数量必须是正整数')
      return
    }
    // 改量同样要过 PIN + nonce：它等价于"按这个数量去下单"
    await openConfirm(advice, 'revise', qty)
  }

  return {
    decidingId,
    rejectingId,
    revisingId,
    reviseQty,
    revising,
    pinDialog,
    receipt,
    receiptBusy,
    rejectChips,
    cardView,
    confirmDisabledTip,
    invalidateConfirmCache,
    clearDecisionState,
    decide,
    loadReceipt,
    refreshReceipt,
    openConfirm,
    onConfirmSubmit,
    startReject,
    startRevise,
    setReviseQty,
    submitRevise,
  }
}