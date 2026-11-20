/**
 * 量化工具类接口（devstudio / engine / packages / compare / prosperity / realtimetest / test-trade）
 */
import request from '../base'

// ==================== 用户引擎管理 /quant/engine ====================
export const getEngineStatus = () => request.get('/quant/engine/status')
export const startEngine = () => request.post('/quant/engine/start')
export const stopEngine = () => request.post('/quant/engine/stop')
export const restartEngine = () => request.post('/quant/engine/restart')
export const engineHealth = () => request.get('/quant/engine/health')
export const engineMetrics = () => request.get('/quant/engine/metrics')
export const engineLogs = (page = 1, size = 50) =>
  request.get('/quant/engine/logs', { params: { page, size } })
export const engineInstances = () => request.get('/quant/engine/instances')

// ==================== pip 包管理 /quant/engine/packages ====================
export const listInstalledPackages = () => request.get('/quant/engine/packages')
export const installPackages = (packages: string[]) =>
  request.post('/quant/engine/packages/install', { packages })
export const uninstallPackages = (packages: string[]) =>
  request.post('/quant/engine/packages/uninstall', { packages })
export const getPipTask = (taskId: number) =>
  request.get(`/quant/engine/packages/task/${taskId}`)
export const packageHistory = () => request.get('/quant/engine/packages/history')
export const packageWhitelist = () => request.get('/quant/engine/packages/whitelist')
export const packageBlacklist = () => request.get('/quant/engine/packages/blacklist')

// ==================== 回测对比 /quant/compare ====================
export interface CompareSubmit {
  taskIds: number[]
  compareType?: string
  name?: string
}
export const submitCompare = (data: CompareSubmit) =>
  request.post('/quant/compare/submit', data)
export const getCompare = (id: number) => request.get(`/quant/compare/${id}`)
export const listCompare = () => request.get('/quant/compare/list')

// ==================== 行业景气度 /quant/prosperity ====================
export const prosperityScore = (industry: string) =>
  request.get('/quant/prosperity/score', { params: { industry } })
export const prosperityRanking = (industries: string[]) =>
  request.post('/quant/prosperity/ranking', industries)

// ==================== 实盘测试 /quant/realtimetest ====================
export const startRealtimeTest = (data: any) =>
  request.post('/quant/realtimetest/start', data)
export const stopRealtimeTest = (testId: string) =>
  request.post(`/quant/realtimetest/${testId}/stop`)
export const listRealtimeSessions = () => request.get('/quant/realtimetest/sessions')
export const realtimeSignals = (testId: string) =>
  request.get(`/quant/realtimetest/${testId}/signals`)
export const realtimeTrace = (testId: string, limit = 100) =>
  request.get(`/quant/realtimetest/${testId}/trace`, { params: { limit } })

// ==================== 全链路测试 /quant/test ====================
export const sendInvalidTrade = (deviceId?: string) =>
  request.post('/quant/test/invalid-trade', null, { params: { deviceId } })

// ==================== 开发工作台 /quant/devstudio ====================
export const saveStrategy = (data: any) =>
  request.post('/quant/devstudio/strategy/save', data)
export const checkStrategyCode = (code: string) =>
  request.get('/quant/devstudio/strategy/check-code', { params: { code } })
export const selfCheckStrategy = (source: string) =>
  request.post('/quant/devstudio/self-check', { source })
export const compileStrategy = (source: string, className: string) =>
  request.post('/quant/devstudio/compile', { source, className })
export const devEngineHealth = () => request.get('/quant/devstudio/engine/health')
export const submitBacktest = (data: any) =>
  request.post('/quant/devstudio/backtest/submit', data)
export const backtestHistory = (strategyId?: number) =>
  request.get('/quant/devstudio/backtest/history', { params: { strategyId } })
export const backtestDetail = (taskId: number) =>
  request.get(`/quant/devstudio/backtest/${taskId}`)
