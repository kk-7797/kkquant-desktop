/**
 * 因子研究（P2）：IC/IR、分层回测、滚动样本外，走本机引擎只读接口。
 *
 * 计算是本机纯函数（不撮合、不落库）；引擎算不出来时在响应体带 error 字段，
 * 这里原样透传，由界面显式展示「判不了 + 原因」，不吞错误、不拿 0 冒充结论。
 */
import { localJson } from '@/api/modules/local'

export interface FactorSpec {
  name: string
  label: string
  description: string
  default_params: Record<string, unknown>
  min_bars: number
}

export interface FactorQuery {
  code: string
  market?: string
  factor: string
  count?: number
  interval?: string
  adjust?: string
  horizon?: number
  layers?: number
  oos_window?: number
  oos_step?: number
  params?: Record<string, unknown>
}

/** 引擎在样本不足/参数非法/常数退化时返回的结构（HTTP 仍 200） */
export interface FactorErrorEnvelope {
  error: string
}

export function isFactorError(v: unknown): v is FactorErrorEnvelope {
  // 空 error 不算错误：否则界面会显示「判不了：」后面空空如也
  return !!v && typeof v === 'object' && typeof (v as FactorErrorEnvelope).error === 'string'
    && (v as FactorErrorEnvelope).error.trim().length > 0
}

export function listFactors(): Promise<{ factors: FactorSpec[] }> {
  return localJson<{ factors: FactorSpec[] }>('/api/factor/factors')
}

export function runFactorIc(q: FactorQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/ic', { method: 'POST', body: JSON.stringify(q) })
}

export function runFactorLayered(q: FactorQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/layered', { method: 'POST', body: JSON.stringify(q) })
}

export function runFactorOos(q: FactorQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/oos', { method: 'POST', body: JSON.stringify(q) })
}

export function runFactorReport(q: FactorQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/report', { method: 'POST', body: JSON.stringify(q) })
}

/** 多标的横截面因子检验请求（P3 深化）：codes 至少 5 只。 */
export interface CrossSectionQuery {
  codes: string[]
  market?: string
  factor: string
  count?: number
  interval?: string
  adjust?: string
  horizon?: number
  layers?: number
  params?: Record<string, unknown>
}

export function runCrossSectionIc(q: CrossSectionQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/cross-section/ic', { method: 'POST', body: JSON.stringify(q) })
}

export function runCrossSectionReport(q: CrossSectionQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/cross-section/report', { method: 'POST', body: JSON.stringify(q) })
}

/** 同一标的多因子横评请求（P3 深化）：factors 留空=全部内置因子。 */
export interface FactorCompareQuery {
  code: string
  market?: string
  factors?: string[]
  count?: number
  interval?: string
  adjust?: string
  horizon?: number
  layers?: number
  oos_window?: number
  oos_step?: number
  params?: Record<string, unknown>
}

export function runFactorCompare(q: FactorCompareQuery): Promise<Record<string, unknown>> {
  return localJson('/api/factor/compare', { method: 'POST', body: JSON.stringify(q) })
}
