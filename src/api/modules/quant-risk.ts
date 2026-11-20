/**
 * 风控监控 API（Phase 2，B10）
 * 后端: RiskController (/quant/risk)
 */
import request from '../base'

export const getRiskPnl = () => request.get('/quant/risk/pnl')

export const getRiskExposure = () => request.get('/quant/risk/exposure')

export const getRiskDrawdown = () => request.get('/quant/risk/drawdown')

export const getRiskAlerts = (params: { limit?: number }) =>
  request.get('/quant/risk/alerts', { params })

export const getRiskTca = (params: { instanceId?: string; startDate?: string; endDate?: string }) =>
  request.get('/quant/risk/tca', { params })
