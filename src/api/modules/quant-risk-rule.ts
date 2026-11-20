/**
 * 风控规则管理 API
 * 后端: RiskRuleController (/quant/risk-rule) + RiskRuleInitController (/quant/risk-rule/init)
 */
import request from '../base'

export interface RiskRuleVO {
  id?: number
  ruleCode?: string
  ruleName?: string
  layer?: string
  scope?: string
  strategyId?: number
  action?: string
  params?: string
  enabled?: number
  description?: string
  priority?: number
  ruleType?: string
  isPreset?: number
  createTime?: string
  updateTime?: string
}

export interface RiskRuleCreateReq {
  ruleCode: string
  ruleName: string
  ruleType: string
  layer?: string
  params: string
  priority: number
  scope: string
  strategyId?: number
  action?: string
  description?: string
}

export interface RiskRuleUpdateReq {
  ruleName?: string
  params?: string
  priority?: number
  description?: string
  enabled: number
}

export interface RiskRuleTypeVO {
  code: string
  name: string
  defaultParams?: string
}

export interface RiskRuleInitResultVO {
  totalCount: number
  successCount: number
  skippedCount: number
  failedCount: number
  details: RiskRuleInitDetail[]
}

export interface RiskRuleInitDetail {
  ruleCode: string
  result: string
  message?: string
}

export const listRiskRules = (params: { pageNum?: number; pageSize?: number; ruleType?: string; enabled?: number; scope?: string }) =>
  request.get('/quant/risk-rule/list', { params })

export const getRiskRule = (ruleId: number) =>
  request.get(`/quant/risk-rule/${ruleId}`)

export const createRiskRule = (data: RiskRuleCreateReq) =>
  request.post('/quant/risk-rule/create', data)

export const updateRiskRule = (ruleId: number, data: RiskRuleUpdateReq) =>
  request.put(`/quant/risk-rule/${ruleId}/update`, data)

export const toggleRiskRule = (ruleId: number, enabled: number) =>
  request.put(`/quant/risk-rule/${ruleId}/toggle`, null, { params: { enabled } })

export const deleteRiskRule = (ruleId: number) =>
  request.delete(`/quant/risk-rule/${ruleId}`)

export const listRuleTypes = () =>
  request.get('/quant/risk-rule/rule-types')

export const listPresetRules = () =>
  request.get('/quant/risk-rule/init/preset/list')

export const initPresetRules = () =>
  request.post('/quant/risk-rule/init/preset')

export const getPresetStatus = () =>
  request.get('/quant/risk-rule/init/preset/status')