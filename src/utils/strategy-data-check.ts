/**
 * 回测/启动前的数据体检（P1）。
 *
 * 三层结论要分开说：
 * - `blocked`：门禁开启且必需数据缺失 → 直接拦住，不给「仍然继续」；
 * - `!ok` 但未 blocked：门禁关闭时的缺失，或只有可选能力缺 → 让用户确认后继续；
 * - `ok`：必需数据齐；warning 仍会返回，由调用方决定是否提示。
 *
 * 不吞异常：体检接口本身失败要让用户看到「没法确认数据齐不齐」，
 * 不能静默放行。
 */
import { ElMessageBox } from 'element-plus'
import {
  checkStrategyData,
  type StrategyDataCheck
} from '@/api/modules/data-capability'

function issueText(check: StrategyDataCheck): string {
  const issues = [...check.errors, ...check.warnings]
  if (!issues.length) return check.summary || '数据体检未通过'
  return issues.map((i) => `${i.message}。建议：${i.action}`).join('；')
}

export interface PreflightOptions {
  /**
   * 弹窗里多给一个「查看全部能力」出口：点了直接去设置页的数据能力面板。
   * 不传就保持原来的单/双按钮，调用方无需关心。
   */
  onViewAllCapabilities?: () => void
}

export async function preflightStrategyData(
  strategyId: string,
  mode: 'backtest' | 'sim' | 'live',
  options: PreflightOptions = {}
): Promise<StrategyDataCheck | null> {
  const viewAll = options.onViewAllCapabilities
  let check: StrategyDataCheck
  try {
    check = await checkStrategyData(strategyId, mode)
  } catch (e) {
    throw new Error(`数据体检失败，无法确认数据是否齐全：${(e as Error)?.message || '接口异常'}`)
  }
  if (check.blocked) {
    if (viewAll) {
      // 被拦下时"知道了"只是关窗，"查看全部能力"才是去修数据
      try {
        await ElMessageBox.confirm(issueText(check), '数据不齐，无法开始', {
          type: 'error',
          confirmButtonText: '知道了',
          cancelButtonText: '查看全部能力'
        })
      } catch {
        viewAll()
      }
    } else {
      await ElMessageBox.alert(issueText(check), '数据不齐，无法开始', {
        type: 'error',
        confirmButtonText: '知道了'
      })
    }
    return null
  }
  if (!check.ok) {
    try {
      await ElMessageBox.confirm(
        `${issueText(check)}${check.gateEnabled ? '' : '（数据门禁未开启，本次仅提示）'}`,
        '数据体检未通过，仍要继续？',
        {
          type: 'warning',
          confirmButtonText: '仍然继续',
          cancelButtonText: viewAll ? '查看全部能力' : '先去修数据'
        }
      )
    } catch {
      viewAll?.()
      return null
    }
  }
  return check
}
