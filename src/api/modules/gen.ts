/**
 * 代码生成 API
 * 后端: GenController (/system/gen)
 */
import request from '@/api/base'

export interface GenTable {
  tableId?: number
  tableName: string
  tableComment?: string
  className?: string
  packageName?: string
  moduleName?: string
  businessName?: string
  functionName?: string
  tplCategory?: string
  crud?: string
  api?: string
  options?: string
  createBy?: string
  createTime?: string
  updateBy?: string
  updateTime?: string
}

export interface GenTableColumn {
  columnId?: number
  tableId?: number
  columnName: string
  columnComment?: string
  columnType: string
  javaType: string
  javaField: string
  isPk: number
  isIncrement: number
  isRequired: number
  isInsert: number
  isEdit: number
  isList: number
  isQuery: number
  queryType: string
  htmlType: string
}

export interface GenQuery {
  pageNum?: number
  pageSize?: number
  tableName?: string
}

/** 分页查询表配置 */
export const getGenPage = (params: GenQuery) =>
  request.get('/system/gen/page', { params })

/** 表配置详情 */
export const getGenById = (tableId: number) =>
  request.get(`/system/gen/${tableId}`)

/** 查询表字段列表 */
export const getGenColumns = (tableId: number) =>
  request.get(`/system/gen/columns/${tableId}`)

/** 查询数据库表列表 */
export const listDbTables = () =>
  request.get('/system/gen/db/tables')

/** 查询数据库表字段 */
export const listDbColumns = (tableName: string) =>
  request.get(`/system/gen/db/columns/${tableName}`)

/** 导入表 */
export const importTable = (tableName: string, config?: Partial<GenTable>) =>
  request.post(`/system/gen/import/${tableName}`, config || {})

/** 修改表配置 */
export const updateGen = (data: GenTable) =>
  request.put('/system/gen', data)

/** 删除表配置 */
export const deleteGen = (tableId: number) =>
  request.delete(`/system/gen/${tableId}`)

/** 预览代码 */
export const previewCode = (tableId: number) =>
  request.get(`/system/gen/preview/${tableId}`)

/** 生成代码 */
export const generateCode = (tableId: number, outputDir?: string) =>
  request.post(`/system/gen/generate/${tableId}`, null, {
    params: { outputDir: outputDir || './generated' }
  })