// Agent 内核宿主适配（W5-1）：把内核需要的三件宿主能力接上，并提供加密密钥库。
//
// - HTTP：复用 `@/agent/http` 的 axios 实例（Bearer / 租户 / Tauri 适配 / 401 统一处理）
// - 登录态：从 user store 读 token（与路由守卫同一份状态）
// - 密钥：桌面端走 Tauri Stronghold 加密快照；非 Tauri（浏览器调试）用内存后端，
//   宁可在重启后重新填 Key，也不把它写进 localStorage / JSON 明文。

import {
  KeyVault,
  MemorySecretBackend,
  configureAgentCore,
  type AgentBackendApi,
  type SecretBackend,
} from '@kk/agent-core'
import { invoke } from '@tauri-apps/api/core'
import { backendApi, resolveApiBase } from './http'
import { getToken } from './auth-bridge'
import { isTauriEnv } from '@/config/server'

/** Stronghold 后端：密钥只进加密快照（Rust 侧 auth.rs 的 secrets 客户端）。 */
class StrongholdSecretBackend implements SecretBackend {
  name = 'stronghold'
  persistent = true
  async get(key: string): Promise<string | null> {
    const v = await invoke<string | null>('get_secret', { key })
    return v ?? null
  }
  async set(key: string, value: string): Promise<void> {
    await invoke('save_secret', { key, value })
  }
  async remove(key: string): Promise<void> {
    await invoke('delete_secret', { key })
  }
}

let configured = false
let vault: KeyVault | null = null

/** 注入宿主依赖（幂等）。App 启动与首次 Agent 调用前都会走到这里。 */
export function ensureAgentHost(): void {
  if (configured) return
  configureAgentCore({
    backendApi: backendApi as unknown as AgentBackendApi,
    getToken,
    resolveApiBase,
  })
  configured = true
}

export function getKeyVault(): KeyVault {
  if (!vault) {
    vault = new KeyVault(isTauriEnv() ? new StrongholdSecretBackend() : new MemorySecretBackend())
  }
  return vault
}

/** 设置页自检展示用：告诉用户密钥到底存在哪。 */
export function secretBackendLabel(): string {
  const v = getKeyVault()
  return v.isPersistent() ? v.backendName : `${v.backendName}（不持久化）`
}
