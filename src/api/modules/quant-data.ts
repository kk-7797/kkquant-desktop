/**
 * 数据接入层（KKDate / DAL）数据集目录 API
 * 后端: kk-quant-data DataCatalogController (/quant/data)
 * 权限点: quant:datasource:list
 * 只代理 core 的 `/v1/datasets`，不触发上游抓取。
 */
import request from '../base'

export interface DalDatasetItem {
  datasetId: string
  schemaVersion: string
  partition: string
  partitionFormat: string
  cadence: string
  writeMode: string
  retention: string
  owner: string
  license: string
}

export interface DalDatasetsResponse {
  version?: string | null
  datasets: DalDatasetItem[]
  degraded?: boolean
  reason?: string | null
}

export async function getDalDatasets(): Promise<DalDatasetsResponse> {
  // 后端统一 R 信封：axios data 里再套一层 { code, msg, data }
  const res = await request.get<DalDatasetsResponse>('/quant/data/datasets')
  const body = (res as unknown as { data?: { data?: DalDatasetsResponse } }).data?.data
  if (!body || typeof body !== 'object') {
    return { datasets: [], degraded: true, reason: '数据接入层返回结构异常' }
  }
  return body
}
