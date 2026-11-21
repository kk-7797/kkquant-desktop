/**
 * 云端能力权益判据（2026-11-21 产品裁决：客户端不设锁、不收费）。
 *
 * 结论：客户端用户**一律视为已开通云端能力**——不做订阅拦截、不提示购买、
 * 不写"免费档不送额度"这类限制。`hasCloudSubscription()` 恒为 true。
 *
 * 为什么保留函数与本地存储结构：后端将来若改回分档/套餐，判据与数据层不用重写，
 * 只要把 `CLIENT_IS_FREE` 关掉即可恢复读取；当前不读订阅记录，避免"本地残留一条过期
 * 套餐"又把人锁回去（客户端已经不收费，锁回去只可能是 bug）。
 *
 * 读的还是本机安全存储、不联网：解锁态下不产生额外请求。
 */
import { CLIENT_IS_FREE } from '@/config/locks'
import { secureStorage } from '@/utils/storage'

const STORAGE_KEY = 'cloud_subscription'

export interface CloudSubscription {
  /** 套餐标识（历史字段，仅在未来恢复分档时读取） */
  planId?: string
  /** 到期时间（ISO） */
  expiresAt?: string
  /** 写入时间 */
  updatedAt?: string
}

/** 是否拥有云端算力权益（云端运行 / 云端回测 / 托管 / 远程） */
export function hasCloudSubscription(): boolean {
  // 客户端不收费：无条件开放
  if (CLIENT_IS_FREE) return true
  const rec = secureStorage.getJSON<CloudSubscription>(STORAGE_KEY)
  if (!rec) return false
  if (rec.expiresAt) {
    const ts = Date.parse(rec.expiresAt)
    if (!Number.isFinite(ts) || ts <= Date.now()) return false
  }
  return Boolean(rec.planId)
}

/** 历史接口：支付成功后写入本地记录。客户端不收费时不调用，仅为将来恢复分档保留 */
export function setCloudSubscription(rec: CloudSubscription): void {
  secureStorage.setJSON(STORAGE_KEY, { ...rec, updatedAt: new Date().toISOString() })
}

/** 云端不可用时的统一文案：客户端不收费，出现这句只可能是通道/配置问题，不是钱的问题 */
export const CLOUD_PAID_MESSAGE =
  '云端能力已开放（客户端不收费）：若这里不可用，是本机到云端的通道或配置尚未就绪，不是订阅问题'
