/**
 * AI 诊断 / 一键修复 API（异常中心）
 * 后端: kk-ai LogDiagnoseController / OneClickFixController (/ai/*)
 * 注意: 该组接口在网关侧通常需要 X-Internal-Secret，
 *       桌面端直接调用若被拒会在 UI 上给出明确错误提示。
 */
import request from '@/api/base'

export interface LogDiagnosePayload {
  log?: string
  context?: string
}

export const logDiagnose = (payload: LogDiagnosePayload) =>
  request.post('/ai/log-diagnose', payload)

export interface OneClickFixPayload {
  target?: string
  log?: string
  scope?: string
}

export const oneClickFixRun = (payload: OneClickFixPayload) =>
  request.post('/ai/one-click-fix/run', payload)

export const getFixProgress = (fixId: string) =>
  request.get(`/ai/one-click-fix/${fixId}`)
