/**
 * 部门管理 API
 * 后端: SysDeptController (/system/dept)
 */
import request from '@/api/base'

export interface SysDept {
  deptId?: number
  parentId?: number
  ancestors?: string
  deptName: string
  orderNum?: number
  leader?: string
  phone?: string
  email?: string
  status: string    // '0'=正常, '1'=停用
  children?: SysDept[]
}

export interface DeptQuery {
  deptName?: string
  status?: string
}

// 部门树
export const getDeptTree = () =>
  request.get('/system/dept/tree')

// 分页列表
export const getDeptList = (params?: DeptQuery) =>
  request.get('/system/dept/list', { params })

// 排除部门的列表
export const getExcludeDeptList = (deptId: number) =>
  request.get(`/system/dept/list/exclude/${deptId}`)

// 详情
export const getDept = (deptId: number) =>
  request.get(`/system/dept/${deptId}`)

// 新增
export const addDept = (data: Partial<SysDept>) =>
  request.post('/system/dept', data)

// 修改
export const updateDept = (data: Partial<SysDept>) =>
  request.put('/system/dept', data)

// 修改状态
export const changeDeptStatus = (deptId: number, status: string) =>
  request.put('/system/dept/status', { deptId, status })

// 删除
export const deleteDept = (deptId: number) =>
  request.delete(`/system/dept/${deptId}`)

// 导出
export const exportDept = (params?: DeptQuery) =>
  request.get('/system/dept/export', { params, responseType: 'blob' })
