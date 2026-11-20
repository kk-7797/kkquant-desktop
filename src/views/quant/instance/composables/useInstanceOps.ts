import { h } from 'vue'
import { ElMessage, ElMessageBox, ElButton } from 'element-plus'
import { INSTANCE_STATUS_TEXT, INSTANCE_STATUS_TYPE } from '@/composables/useQuantStream'

/** 实例项类型（与主页面保持一致的结构，仅声明用） */
export interface InstanceItemLike {
  instanceId: string
  strategyId?: number
  strategyName?: string
  version?: number | string
  status?: string
  accountId?: string
  positions?: Array<{ symbol: string }>
  [k: string]: unknown
}

export type OpKind = '启动' | '停止' | '暂停' | '删除'

/** 后端未在此时长内确认则视为"后台仍在执行"，避免按钮无限转圈 */
export const OP_TIMEOUT_MS = 15_000

/** 从 axios 错误中安全提取可读信息与例外编号（后端 R 体附 exceptionId） */
export function extractErr(e: unknown): { msg: string; exceptionId?: string } {
  const err = e as any
  const d = err?.response?.data ?? err?.data ?? err ?? {}
  return {
    msg: String(d?.msg ?? d?.message ?? err?.message ?? '未知错误'),
    exceptionId: String(d?.exceptionId ?? d?.data?.exceptionId ?? '') || undefined,
  }
}

export async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('已复制')
  } catch {
    ElMessage.warning('复制失败，请手动记录')
  }
}

/** 失败回执：说清"错在哪 + 怎么办"，并给出可复制的例外编号 */
export function notifyOpFailure(op: OpKind, e: unknown) {
  const { msg, exceptionId } = extractErr(e)
  ElMessageBox.alert(
    h('div', null, [
      h('div', null, `${op}失败：${msg}`),
      exceptionId
        ? h('div', { style: 'margin-top:8px;display:flex;align-items:center;gap:8px' }, [
            h('span', { style: 'color:var(--text-color-secondary);font-size:12px' }, `例外编号：${exceptionId}`),
            h(ElButton, { size: 'small', link: true, onClick: () => copyText(exceptionId) }, () => '复制'),
          ])
        : null,
    ]),
    `${op}失败`,
    { confirmButtonText: '知道了', type: 'error' }
  )
}

export function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(Object.assign(new Error('timeout'), { __timeout: true })), ms)
    p.then(
      (v) => { clearTimeout(timer); resolve(v) },
      (err) => { clearTimeout(timer); reject(err) }
    )
  })
}

/**
 * 统一执行实例操作：
 * - 乐观更新卡片状态，失败自动回滚，避免"卡片显示与实际不一致"
 * - 超时不再无限 loading，而是提示用户刷新确认
 * - 成功/失败均有明确回执，失败附例外编号
 */
export async function runInstanceOp(
  inst: InstanceItemLike,
  op: OpKind,
  optimisticStatus: string | undefined,
  api: () => Promise<unknown>,
  ctx: {
    instances: { value: InstanceItemLike[] }
    loadInstances: () => Promise<void>
  }
) {
  const id = inst.instanceId
  const target = ctx.instances.value.find((i) => i.instanceId === id)
  const prevStatus = target?.status
  if (target && optimisticStatus) target.status = optimisticStatus as InstanceItemLike['status']

  try {
    await withTimeout(api(), OP_TIMEOUT_MS)
    ElMessage.success(`实例已${op}`)
    await ctx.loadInstances()
  } catch (e: unknown) {
    if ((e as any)?.__timeout) {
      ElMessage.warning(`${op}指令已提交，但后端未在 ${OP_TIMEOUT_MS / 1000} 秒内确认，请点击「刷新」查看最新状态`)
      await ctx.loadInstances().catch(() => {})
      return
    }
    // 回滚乐观更新，保证卡片状态与后端一致
    const cur = ctx.instances.value.find((i) => i.instanceId === id)
    if (cur && prevStatus) cur.status = prevStatus
    notifyOpFailure(op, e)
  }
}

export interface RiskConfirmOptions {
  op: string
  title: string
  inst: InstanceItemLike
  /** 影响清单：把"会发生什么"说清楚，而不是只问"确定吗" */
  impacts: string[]
  /** 高风险场景（如带持仓停止）需输入实例 ID 后 6 位，防止误触 */
  requireTypedConfirm?: boolean
}

/**
 * 是否需要"输入实例 ID 后 6 位"的强确认。
 *
 * 原则：仅在存在真实资金风险（实例运行中 且 持有仓位）时才强确认，
 * 其余场景只做影响清单确认，避免日常操作负担过重。
 */
export function requiresTypedConfirm(inst: InstanceItemLike): boolean {
  const holdings = inst.positions?.length ?? 0
  const running = inst.status === 'RUNNING' || inst.status === 'PAUSED'
  return running && holdings > 0
}

/** 危险操作前置确认：影响预览 + 必要时输入实例 ID 二次确认 */
export async function confirmRiskOp(opts: RiskConfirmOptions): Promise<boolean> {
  const { op, title, inst, impacts } = opts
  const message = h('div', null, [
    h('div', { style: 'margin-bottom:8px' }, [
      h('span', null, `${inst.strategyName || '实例'} `),
      h('span', { style: 'color:var(--text-color-secondary);font-family:monospace' }, inst.instanceId),
    ]),
    h(
      'ul',
      { style: 'margin:8px 0;padding-left:18px;color:var(--text-color-regular,var(--text-color-primary));line-height:1.9' },
      impacts.filter(Boolean).map((t) => h('li', null, t))
    ),
  ])

  try {
    if (opts.requireTypedConfirm) {
      const suffix = inst.instanceId.slice(-6)
      const res = await ElMessageBox.prompt(`请输入实例 ID 后 6 位（${suffix}）以确认${op}`, title, {
        confirmButtonText: `确认${op}`,
        cancelButtonText: '取消',
        type: 'warning',
        inputPlaceholder: suffix,
        inputValidator: (v: string) => (v?.trim() === suffix ? true : `输入不匹配，请输入 ${suffix}`),
      })
      return String(res?.value ?? '').trim() === suffix
    }
    await ElMessageBox.confirm(message, title, {
      confirmButtonText: `确认${op}`,
      cancelButtonText: '取消',
      type: 'warning',
    })
    return true
  } catch {
    return false
  }
}

export const statusText = (s?: string) => (INSTANCE_STATUS_TEXT as Record<string, string>)[s ?? ''] ?? s ?? '-'
export const statusTagType = (s?: string): 'info' | 'success' | 'warning' | 'danger' | 'primary' | undefined => (INSTANCE_STATUS_TYPE as Record<string, string>)[s ?? ''] as any

export function formatTs(ts?: number) {
  if (!ts) return '-'
  return new Date(ts).toLocaleString('zh-CN', { hour12: false })
}