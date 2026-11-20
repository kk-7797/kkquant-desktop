/**
 * 字典管理 API
 * 后端: SysDictController (/system/dict)
 */
import request from '@/api/base'

// 字典类型
export interface SysDictType {
  dictId?: number
  dictName: string
  dictType: string
  status: string
  remark?: string
  createTime?: string
  cssClass?: string
  listClass?: string
}

export interface DictTypeQuery {
  pageNum?: number
  pageSize?: number
  dictName?: string
  dictType?: string
  status?: string
}

// 字典数据
export interface SysDictData {
  dictCode?: number
  dictType: string
  dictLabel: string
  dictValue: string
  dictSort: number
  cssClass?: string
  listClass?: string
  isDefault?: string
  status: string
  remark?: string
  createTime?: string
}

export interface DictDataQuery {
  pageNum?: number
  pageSize?: number
  dictType: string
  dictLabel?: string
  status?: string
}

// ========== 字典类型 ==========
export const getDictTypeList = (params: DictTypeQuery) =>
  request.get('/system/dict/type/list', { params })

export const getDictType = (dictId: number) =>
  request.get(`/system/dict/type/${dictId}`)

export const addDictType = (data: Partial<SysDictType>) =>
  request.post('/system/dict/type', data)

export const updateDictType = (data: Partial<SysDictType>) =>
  request.put('/system/dict/type', data)

export const deleteDictType = (dictIds: string) =>
  request.delete(`/system/dict/type/${dictIds}`)

export const refreshDictCache = () =>
  request.delete('/system/dict/type/cache/refresh')

// ========== 字典数据 ==========
export const getDictDataList = (params: DictDataQuery) =>
  request.get('/system/dict/data/list', { params })

export const getDictData = (dictCode: number) =>
  request.get(`/system/dict/data/${dictCode}`)

export const getDictDataByType = (dictType: string) =>
  request.get(`/system/dict/data/type/${dictType}`)

export const addDictData = (data: Partial<SysDictData>) =>
  request.post('/system/dict/data', data)

export const updateDictData = (data: Partial<SysDictData>) =>
  request.put('/system/dict/data', data)

export const deleteDictData = (dictCodes: string) =>
  request.delete(`/system/dict/data/${dictCodes}`)

// ========== 导出 ==========
export const exportDictType = (params: DictTypeQuery) =>
  request.get('/system/dict/type/export', { params, responseType: 'blob' })

export const exportDictData = (params: DictDataQuery) =>
  request.get('/system/dict/data/export', { params, responseType: 'blob' })
