/**
 * 用户能力标签 API
 * 后端: UserCapabilityController (/quant/user-capability)
 * 对应 PRD-TerminalRoleLayering V1.1 §4.1 模块 A
 */
import request from '@/api/base'
import type { AxiosResponse } from 'axios'
import type { UserCapability } from '@/types/user-capability'

export interface UserCapabilityResult {
  capability: string
}

type CapabilityResponse = AxiosResponse<{ code: number; data: UserCapabilityResult }>

/**
 * 查询当前用户能力标签（无记录时后端返回默认 STANDARD）
 */
export const getUserCapability = (): Promise<CapabilityResponse> =>
  request.get('/quant/user-capability')

/**
 * 切换能力标签（仅视图层，后端数据与配置共享，历史配置零丢失）
 */
export const updateUserCapability = (capability: UserCapability): Promise<CapabilityResponse> =>
  request.put('/quant/user-capability', { capability })
