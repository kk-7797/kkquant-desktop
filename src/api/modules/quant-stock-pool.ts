/**
 * 股票池管理 API
 * 后端: StockPoolController (/quant/stock-pool)
 */
import request from '../base'

export interface StockPool {
  poolId?: number
  poolName?: string
  poolType?: string
  description?: string
  isPublic?: number
  userId?: number
}

export interface StockPoolItem {
  itemId?: number
  poolId?: number
  thscode?: string
  tickerName?: string
  weight?: number
  addedReason?: string
}

export const listStockPools = (poolType?: string) =>
  request.get('/quant/stock-pool/list', { params: { poolType } })

export const saveStockPool = (data: Partial<StockPool>) =>
  request.post('/quant/stock-pool/save', data)

export const deleteStockPool = (poolId: number) =>
  request.delete(`/quant/stock-pool/${poolId}`)

export const listPoolItems = (poolId: number) =>
  request.get(`/quant/stock-pool/${poolId}/items`)

export const addTickers = (poolId: number, thscodes: string[]) =>
  request.post(`/quant/stock-pool/${poolId}/tickers/add`, thscodes)

export const removeTickers = (poolId: number, thscodes: string[]) =>
  request.post(`/quant/stock-pool/${poolId}/tickers/remove`, thscodes)

export const importFromScreen = (poolId: number, thscodes: string[]) =>
  request.post(`/quant/stock-pool/${poolId}/import-from-screen`, thscodes)