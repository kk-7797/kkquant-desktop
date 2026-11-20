/**
 * 定时任务 API
 * 后端: SysJobController (/system/job)
 */
import request from '../base'

// ==================== 任务管理 ====================
export interface SysJob {
  jobId?: number
  jobName: string
  jobGroup: string
  invokeTarget: string
  jobType: string      // JAVA | HTTP | SCRIPT
  cronExpression: string
  misfirePolicy: string // DO_NOTHING | FIRE_NOW | IGNORE_MISFIRE
  concurrent: string   // 0=允许并发 1=禁止并发
  status: string       // 0=正常 1=暂停
  params?: string
  retryCount?: number
  retryInterval?: number
  timeout?: number
  remark?: string
  createTime?: string
  updateTime?: string
  tenantId?: string
}

export interface JobQuery {
  pageNum?: number
  pageSize?: number
  jobName?: string
  jobGroup?: string
  status?: string
}

export interface JobInstance {
  instanceId: number
  jobId: number
  jobName: string
  triggerTime: string
  startTime?: string
  endTime?: string
  duration?: number    // ms
  status: string       // PENDING | RUNNING | SUCCESS | FAIL | TIMEOUT
  errorMessage?: string
  logContent?: string
  retryIndex?: number
  tenantId?: string
}

export interface InstanceQuery {
  pageNum?: number
  pageSize?: number
  jobId?: number
  jobName?: string
  status?: string
}

/** 任务列表 */
export const getJobPage = (params: JobQuery) =>
  request.get<{ data: { records: SysJob[]; total: number } }>('/system/job/page', { params })

/** 任务详情 */
export const getJobById = (jobId: number) =>
  request.get(`/system/job/${jobId}`)

/** 新增任务 */
export const addJob = (data: SysJob) =>
  request.post('/system/job', data)

/** 修改任务 */
export const updateJob = (data: SysJob) =>
  request.put('/system/job', data)

/** 删除任务 */
export const deleteJob = (jobId: number) =>
  request.delete(`/system/job/${jobId}`)

/** 修改状态（启停） */
export const changeJobStatus = (jobId: number, status: string) =>
  request.put(`/system/job/status/${jobId}/${status}`)

/** 立即执行一次 */
export const triggerJob = (jobId: number) =>
  request.post(`/system/job/trigger/${jobId}`)

/** 执行日志列表 */
export const getInstancePage = (params: InstanceQuery) =>
  request.get('/system/job/instance/page', { params })

/** 执行日志详情 */
export const getInstanceById = (instanceId: number) =>
  request.get(`/system/job/instance/${instanceId}`)

/** 导出任务 */
export const exportJob = (query: JobQuery) =>
  request.get('/system/job/export', { params: query, responseType: 'blob' })

// ==================== SQL 查询配置 ====================
export interface SysSqlQuery {
  queryId?: number
  queryCode: string
  queryName: string
  sqlType: string      // SELECT（默认）
  sqlText: string
  resultPolicy: string // COUNT_ONLY | PASS_CONTEXT | FULL
  paramsSchema?: string // 参数定义 JSON 数组字符串
  timeoutSec?: number
  datasource?: string  // master（默认）
  enabled?: number     // 0=禁用 1=启用
  remark?: string
  createTime?: string
  tenantId?: string
}

export interface SqlQueryQuery {
  pageNum?: number
  pageSize?: number
  queryName?: string
  sqlType?: string
  enabled?: number
}

/** SQL 查询配置列表 */
export const getSqlQueryPage = (params: SqlQueryQuery) =>
  request.get<{ data: { records: SysSqlQuery[]; total: number } }>('/system/sql-query/page', { params })

/** SQL 查询配置详情 */
export const getSqlQueryById = (queryId: number) =>
  request.get(`/system/sql-query/${queryId}`)

/** 新增 SQL 查询配置 */
export const addSqlQuery = (data: SysSqlQuery) =>
  request.post('/system/sql-query', data)

/** 修改 SQL 查询配置 */
export const updateSqlQuery = (data: SysSqlQuery) =>
  request.put('/system/sql-query', data)

/** 删除 SQL 查询配置 */
export const deleteSqlQuery = (queryId: number) =>
  request.delete(`/system/sql-query/${queryId}`)

/** 切换启用状态 */
export const toggleSqlQueryEnabled = (queryId: number) =>
  request.post(`/system/sql-query/enabled/${queryId}`)

// ==================== 任务流管理（SysTaskFlowController /system/task-flow） ====================
export interface SysTaskFlow {
  flowId?: number
  flowName: string
  flowCode: string
  description?: string
  flowConfig?: string
  notifyConfig?: string
  cronExpression?: string
  triggerType?: string   // MANUAL | TRIGGER
  triggerMode?: string   // CRON | TIMELINE
  status?: number        // 0=草稿 1=已发布 2=已下线
  isEnabled?: number     // 0=禁用 1=启用
  version?: number
  createTime?: string
  updateTime?: string
}

export interface TaskFlowQuery {
  pageNum?: number
  pageSize?: number
  flowName?: string
  status?: string
}

export interface TaskFlowInstanceQuery {
  pageNum?: number
  pageSize?: number
  flowId?: number
  status?: string
}

/** 任务流列表 */
export const getTaskFlowPage = (params: TaskFlowQuery) =>
  request.get('/system/task-flow/page', { params })

export const getTaskFlowById = (flowId: number) =>
  request.get(`/system/task-flow/${flowId}`)

export const addTaskFlow = (data: SysTaskFlow) =>
  request.post('/system/task-flow', data)

export const updateTaskFlow = (data: SysTaskFlow) =>
  request.put('/system/task-flow', data)

export const deleteTaskFlow = (flowId: number) =>
  request.delete(`/system/task-flow/${flowId}`)

export const publishTaskFlow = (flowId: number) =>
  request.post(`/system/task-flow/publish/${flowId}`)

export const offlineTaskFlow = (flowId: number) =>
  request.post(`/system/task-flow/offline/${flowId}`)

export const changeTaskFlowEnabled = (flowId: number, isEnabled: number) =>
  request.post(`/system/task-flow/enabled/${flowId}/${isEnabled}`)

export const triggerTaskFlow = (flowId: number, businessDate?: string) =>
  request.post(`/system/task-flow/trigger/${flowId}`, null, { params: { businessDate } })

export const getTaskFlowInstancePage = (params: TaskFlowInstanceQuery) =>
  request.get('/system/task-flow/instance/page', { params })

export const getTaskFlowInstanceDetail = (instanceId: number) =>
  request.get(`/system/task-flow/instance/${instanceId}`)

export const getTaskFlowNodeInstances = (instanceId: number) =>
  request.get(`/system/task-flow/instance/${instanceId}/nodes`)

/** 清算流程监控：按业务日期查询节点预展示记录 */
export const getTaskFlowDisplay = (bizDate: string) =>
  request.get('/system/task-flow/display', { params: { bizDate } })

// ==================== 任务定义（SysTaskDefinitionController /system/task-definition） ====================
export const getTaskDefinitionPage = (params: { pageNum?: number; pageSize?: number; taskName?: string; taskType?: string; status?: string }) =>
  request.get('/system/task-definition/page', { params })
export const getTaskDefinitionById = (taskId: number) =>
  request.get(`/system/task-definition/${taskId}`)
export const addTaskDefinition = (data: any) =>
  request.post('/system/task-definition', data)
export const updateTaskDefinition = (data: any) =>
  request.put('/system/task-definition', data)
export const deleteTaskDefinition = (taskId: number) =>
  request.delete(`/system/task-definition/${taskId}`)
export const listEnabledTaskDefinitions = () =>
  request.get('/system/task-definition/all-enabled')
