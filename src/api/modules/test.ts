/**
 * 自动化自测 & 中继配置 API
 */
import request from '../base'

// ==================== 自动化自测（SysAutoTestController /system/auto-test） ====================
export const autoTestTaskPage = (params: { pageNum?: number; pageSize?: number; taskName?: string; triggerType?: string; status?: number | string }) =>
  request.get('/system/auto-test/task/page', { params })
export const getAutoTestTask = (taskId: number) =>
  request.get(`/system/auto-test/task/${taskId}`)
export const addAutoTestTask = (data: any) =>
  request.post('/system/auto-test/task', data)
export const updateAutoTestTask = (data: any) =>
  request.put('/system/auto-test/task', data)
export const deleteAutoTestTask = (taskId: number) =>
  request.delete(`/system/auto-test/task/${taskId}`)
export const toggleAutoTestStatus = (taskId: number) =>
  request.post(`/system/auto-test/task/${taskId}/toggle-status`)
export const createAutoTestRun = (taskId: number, triggerSource?: string) =>
  request.post(`/system/auto-test/run/${taskId}`, null, { params: { triggerSource } })
export const updateAutoTestRun = (data: any) =>
  request.put('/system/auto-test/run', data)
export const getAutoTestRun = (runId: number) =>
  request.get(`/system/auto-test/run/${runId}`)
export const autoTestRunPage = (params: { pageNum?: number; pageSize?: number; taskId?: number; status?: string }) =>
  request.get('/system/auto-test/run/page', { params })
export const saveAutoTestReport = (data: any) =>
  request.post('/system/auto-test/report', data)
export const getAutoTestReportByRun = (runId: number) =>
  request.get(`/system/auto-test/report/run/${runId}`)
export const saveAutoTestFixRecord = (data: any) =>
  request.post('/system/auto-test/fix-record', data)
export const listAutoTestFixRecords = (runId: number) =>
  request.get(`/system/auto-test/fix-record/${runId}`)

// ==================== 中继配置状态（RelayConfigController /quant/relay） ====================
export const getRelayConfigStatus = () =>
  request.get('/quant/relay/config-status')
