/**
 * 云端付费订阅的本地判据（2026-11-17 口径：「云端必须收费」）。
 *
 * 现状：后端还没有下发"套餐/权益"字段，前端不能假装知道用户买了什么。
 * 所以这里只做一件确定的事——**默认没有云端权益**，任何云端算力入口都按"未订阅"处理；
 * 真正买过之后由登录响应 / 支付回调写入本机，界面才解锁。
 *
 * 为什么不做"免费额度"：
 *  - 免费额度一旦存在，就等于把云端算力的成本摊到产品上；用户这次明确要求「云端必须收费」，
 *    所以免费档一律只保证本机跑通，不给云端额度（与 §14 D2 的"只锁云端算力"一致，
 *    只是把"少量额度"这条补丁撤掉）。
 *
 * 读的是本机安全存储，不联网：没订阅时不产生任何云端请求。
 */
import { secureStorage } from '@/utils/storage'

const STORAGE_KEY = 'cloud_subscription'

export interface CloudSubscription {
  /** 套餐标识（后端支付成功后写入；当前无后端字段，留空即未订阅） */
  planId?: string
  /** 到期时间（ISO）；过期视为未订阅 */
  expiresAt?: string
  /** 写入时间 */
  updatedAt?: string
}

/** 是否拥有云端算力权益（云端运行 / 云端回测 / 托管 / 远程）。默认 false */
export function hasCloudSubscription(): boolean {
  const rec = secureStorage.getJSON<CloudSubscription>(STORAGE_KEY)
  if (!rec) return false
  if (rec.expiresAt) {
    const ts = Date.parse(rec.expiresAt)
    // 解析不了就当已过期：宁可多拦一次，也不让过期权益白用云端算力
    if (!Number.isFinite(ts) || ts <= Date.now()) return false
  }
  return Boolean(rec.planId)
}

/** 支付成功后由登录/支付流程调用；未接支付前不要调用，避免"看起来买了" */
export function setCloudSubscription(rec: CloudSubscription): void {
  secureStorage.setJSON(STORAGE_KEY, { ...rec, updatedAt: new Date().toISOString() })
}

/** 云端收费的统一文案：所有"点云端"的地方都说同一句，避免各页各写一套 */
export const CLOUD_PAID_MESSAGE =
  '云端算力是付费订阅能力：未订阅时只能在本机运行/回测，本机结果与云端口径一致'
