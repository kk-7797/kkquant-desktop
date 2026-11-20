/**
 * 标的筛选器 API
 * 后端: ScreenerController (/quant/screener)
 */
import request from '../base'

export interface ScreenerTemplate {
  templateId?: number
  templateName?: string
  conditionsJson?: string
  isShared?: number
  userId?: number
}

export const screen = (data: Record<string, unknown>, params: { pageNum?: number; pageSize?: number }) =>
  request.post('/quant/screener/screen', data, { params })

export const saveScreenerTemplate = (data: Partial<ScreenerTemplate>) =>
  request.post('/quant/screener/templates', data)

export const listScreenerTemplates = () =>
  request.get('/quant/screener/templates')

export const shareScreenerTemplate = (templateId: number) =>
  request.put(`/quant/screener/templates/${templateId}/share`)