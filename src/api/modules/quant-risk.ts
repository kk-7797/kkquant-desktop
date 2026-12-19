/**
 * 风控监控 API（Phase 2，B10）
 * 后端: RiskController (/quant/risk)
 */
import request from '../base'
import { useUserStore } from '@/stores/user'
import { localJson } from './local/http'

export const getRiskPnl = () => request.get('/quant/risk/pnl')

export const getRiskExposure = () => request.get('/quant/risk/exposure')

export const getRiskDrawdown = () => request.get('/quant/risk/drawdown')

export const getRiskAlerts = (params: { limit?: number }) =>
  request.get('/quant/risk/alerts', { params })

/**
 * 本机 TCA：quant-desk `/api/risk/tca`（基于已成交信号的佣金/滑点拆解）。
 * 保持在线 `(await getRiskTca()).data` 的返回形态。
 */
export async function getLocalRiskTca() {
  const payload = await localJson<Record<string, unknown>>('/api/risk/tca')
  return { data: payload }
}

/**
 * TCA 交易成本分析。单机模式直连本机 quant-desk；在线模式走
 * `GET /quant/risk/tca`（instanceId / startDate / endDate 可选）。
 */
export const getRiskTca = async (params: { instanceId?: string; startDate?: string; endDate?: string }) => {
  let standalone = false
  try {
    standalone = Boolean(useUserStore().isStandalone)
  } catch {
    standalone = false
  }
  if (standalone) return getLocalRiskTca()
  return request.get('/quant/risk/tca', { params })
}