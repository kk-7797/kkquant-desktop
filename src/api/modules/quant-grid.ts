/**
 * 在线网格交易引擎 API（/quant/grid）
 * 后端: GridController（网格战略配置 / 单元格生成 / 启动 GRID_START 命令）
 * 注意：这是网格交易引擎，不是回测参数扫描。
 */
import request from '@/api/base'

export interface GridConfigEntity {
  id?: number
  strategyId?: number
  symbol?: string
  market?: string
  mode?: string
  lowerPrice?: number
  upperPrice?: number
  gridCount?: number
  totalCapital?: number
  limitUpPct?: number
  limitDownPct?: number
  tPlus1?: number
  status?: string
  statusReason?: string
  createTime?: string
  updateTime?: string
}

export interface GridCellEntity {
  id?: number
  strategyId?: number
  symbol?: string
  cellIndex?: number
  buyPrice?: number
  sellPrice?: number
  orderStatus?: string
  restingOrderId?: string
  filledQty?: number
  filledPrice?: number
  filledAt?: string
  createTime?: string
  updateTime?: string
}

export interface GridStartResult {
  configId?: number
  commandId?: number
  command?: string
  status?: string
  message?: string
}

export interface GridConfigReq {
  symbol: string
  market: string
  mode: string
  lowerPrice: number
  upperPrice: number
  gridCount: number
  totalCapital?: number
}

export function saveGridConfig(strategyId: number, data: GridConfigReq) {
  return request.post(`/quant/grid/${strategyId}/config`, data)
}

export function listGridConfigs(strategyId: number) {
  return request.get(`/quant/grid/${strategyId}/configs`)
}

export function generateGridCells(
  strategyId: number,
  data: { configId: number; prevClose?: number },
) {
  return request.post(`/quant/grid/${strategyId}/cells/generate`, data)
}

export function listGridCells(
  strategyId: number,
  params: { symbol: string; page?: number; size?: number },
) {
  return request.get(`/quant/grid/${strategyId}/cells`, { params })
}

export function startGrid(configId: number) {
  return request.post(`/quant/grid/${configId}/start`)
}