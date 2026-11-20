/**
 * 用户中继管理 API 模块
 * 对接 UserRelayController (/quant/relay/user/*)，走主后端 Token + X-Tenant-Id 认证
 * 替代原 relayApi（直连 relay 8001 + Basic Auth），实现租户级隔离
 */
import request from '../base'
import { unwrapApi } from '@/utils/api-response'

const BASE = '/quant/relay/user'

export const userRelayApi = {
  // ── 设备 ───────────────────────────────────────────────
  listDevices: (params: Record<string, unknown> = {}) =>
    request.get(`${BASE}/devices`, { params }).then(unwrapApi),

  unbindDevice: (deviceId: string) => request.delete(`${BASE}/devices/${deviceId}`).then(unwrapApi),

  addDevice: (data: {
    deviceName: string
    deviceFp?: string
    userId?: number
    broker?: string
    brokerConfig?: Record<string, unknown>
  }) => request.post(`${BASE}/devices`, data).then(unwrapApi),

  generateKeypair: (deviceId: string) =>
    request.post(`${BASE}/devices/${deviceId}/generate-keypair`).then(unwrapApi),

  // ── API Key ────────────────────────────────────────────
  listApiKeys: () => request.get(`${BASE}/api-keys`).then(unwrapApi),

  createApiKey: (data: { name: string; scope?: string; deviceId?: string; userId?: number; rateLimit?: number }) =>
    request.post(`${BASE}/api-keys`, data).then(unwrapApi),

  deleteApiKey: (keyHash: string) => request.delete(`${BASE}/api-keys/${keyHash}`).then(unwrapApi),

  pushApiKeyToJava: (keyHash: string) =>
    request.post(`${BASE}/api-keys/${keyHash}/push`).then(unwrapApi),

  // ── 仪表盘 ─────────────────────────────────────────────
  getDashboard: () => request.get(`${BASE}/dashboard`).then(unwrapApi),

  getRecentCalls: (limit = 50) =>
    request.get(`${BASE}/recent-calls`, { params: { limit } }).then(unwrapApi),

  // ── 配对码 ─────────────────────────────────────────────
  listPendingCodes: () => request.get(`${BASE}/pending-codes`).then(unwrapApi),

  confirmPendingCode: (code: string) =>
    request.post(`${BASE}/pending-codes/${code}/confirm`).then(unwrapApi),

  revokePendingCode: (code: string) =>
    request.delete(`${BASE}/pending-codes/${code}`).then(unwrapApi),

  // ── 激活码（三步引导）─────────────────────────────────
  // 后端映射为 POST /quant/relay/user/devices/init-provision，旧路径 404
  initProvision: (data: { accountName: string; remark?: string }) =>
    request.post(`${BASE}/devices/init-provision`, data).then(unwrapApi),

  // ── 配置（只读快照）────────────────────────────────────
  getConfig: () => request.get(`${BASE}/config`).then(unwrapApi),

  // ── 券商能力目录（代理到 relay GET /api/brokers）────────
  // 前端据此渲染券商选择下拉与专属配置表单；主后端需将 /quant/relay/user/brokers
  // 代理到 relay /api/brokers。
  getBrokers: () => request.get(`${BASE}/brokers`).then(unwrapApi),

  // ── SM2 配对记录（信任锚）─────────────────────────────
  listSm2Devices: (params: { keyword?: string; enabled?: boolean; page?: number; pageSize?: number } = {}) =>
    request.get(`${BASE}/sm2-devices`, { params }).then(unwrapApi),

  getSm2Device: (deviceId: string) => request.get(`${BASE}/sm2-devices/${deviceId}`).then(unwrapApi),

  createSm2Device: (data: { deviceId: string; publicKey: string; permissions: string[]; enabled: boolean; tenantId?: string; userId?: string }) =>
    request.post(`${BASE}/sm2-devices`, data).then(unwrapApi),

  updateSm2Device: (deviceId: string, data: Partial<{ publicKey: string; permissions: string[]; enabled: boolean; userId: string; tenantId: string }>) =>
    request.put(`${BASE}/sm2-devices/${deviceId}`, data).then(unwrapApi),

  deleteSm2Device: (deviceId: string) => request.delete(`${BASE}/sm2-devices/${deviceId}`).then(unwrapApi),

  generateSm2Keypair: () =>
    request.post(`${BASE}/sm2-devices/generate-keypair`).then(unwrapApi),

  getSm2ServerPubkey: () =>
    request.get(`${BASE}/sm2-devices/server-pubkey`).then(unwrapApi),

  sm2TenantOptions: () =>
    request.get(`${BASE}/sm2-devices/tenant-options`).then(unwrapApi),

  sm2UserOptions: (tenantId?: string) =>
    request.get(`${BASE}/sm2-devices/user-options`, { params: { tenantId } }).then(unwrapApi),
}