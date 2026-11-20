/**
 * 岗位管理 API
 * 后端: SysPostController (/system/post)
 */
import request from '@/api/base'

export interface SysPost {
  postId?: number
  postCode: string
  postName: string
  postSort: number
  status: string
  remark?: string
  createTime?: string
}

export interface PostQuery {
  pageNum?: number
  pageSize?: number
  postCode?: string
  postName?: string
  status?: string
}

export const getPostList = (params: PostQuery) =>
  request.get('/system/post/list', { params })

export const getAllPosts = () =>
  request.get('/system/post/all')

export const getPost = (postId: number) =>
  request.get(`/system/post/${postId}`)

export const addPost = (data: Partial<SysPost>) =>
  request.post('/system/post', data)

export const updatePost = (data: Partial<SysPost>) =>
  request.put('/system/post', data)

export const deletePost = (postIds: string) =>
  request.delete(`/system/post/${postIds}`)

// 导出
export const exportPost = (params: PostQuery) =>
  request.get('/system/post/export', { params, responseType: 'blob' })
