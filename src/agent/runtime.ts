// MCP 客户端单例：kk-desktop 里工具统一走 backend 模式——直连网关 REST（策略/回测/风控/交易），
// 不依赖本地 Node 工具服务（apps/Agent 的 remote 模式在客户端形态里没有部署位）。

import { MCPClient, LocalStorageStore } from '@kk/agent-core'
import { hasRealLogin } from './auth-bridge'

// 未登录时退回 local 模式（纯本地演示数据，不出网），已登录走真实后端链路。
const store = new LocalStorageStore()

export const mcpClient = new MCPClient({
  mode: hasRealLogin() ? 'backend' : 'local',
  baseUrl: '',
  store,
  userId: 'local-user',
})

/** 登录/登出后重新对齐工具执行模式。 */
export function syncMcpMode(): void {
  mcpClient.setOptions({ mode: hasRealLogin() ? 'backend' : 'local' })
}
