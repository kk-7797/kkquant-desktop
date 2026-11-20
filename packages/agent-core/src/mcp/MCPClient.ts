// MCP Client（设计 §3.2 / §6.2 I-05）。
// 支持两种执行模式：
//  - remote：HTTP POST /mcp/tools/call 到 quant-tool-server（默认，经 Vite 代理到 :8787）
//  - local：直接在客户端内执行同一份工具实现（Local Mode，无服务端依赖即可演示全链路）
// tools/list 用于启动时同步工具 Schema，保证模型看到的工具描述与服务端一致。

import axios from 'axios'
import type { McpToolCall, McpToolDef, McpToolResult } from '../types'
import { dispatchTool, TOOL_DEFS } from './localTools'
import { dispatchBackendTool } from './backendTools'
import type { StoreBackend } from './store'

export interface MCPClientOptions {
  mode: 'remote' | 'local' | 'backend'
  baseUrl?: string // remote 模式
  store?: StoreBackend // local 模式
  userId?: string
  /** 鉴权 Bearer Token（remote）。 */
  token?: string
}

export class MCPClient {
  private opts: MCPClientOptions

  constructor(opts: MCPClientOptions) {
    this.opts = opts
  }

  setOptions(opts: Partial<MCPClientOptions>) {
    this.opts = { ...this.opts, ...opts }
  }

  async listTools(): Promise<McpToolDef[]> {
    // local / backend 共用同一份工具目录（工具名一致，仅执行后端不同）。
    if (this.opts.mode === 'local' || this.opts.mode === 'backend') return TOOL_DEFS
    const res = await axios.get<{ tools: McpToolDef[] }>(
      `${this.opts.baseUrl}/mcp/tools/list`,
      { headers: this.authHeaders() }
    )
    return res.data.tools
  }

  async callTool(call: McpToolCall): Promise<McpToolResult> {
    if (this.opts.mode === 'local') {
      const result = await dispatchTool(call.tool, call.arguments ?? {}, {
        store: this.opts.store!,
        userId: this.opts.userId ?? 'local-user'
      })
      return { result }
    }
    if (this.opts.mode === 'backend') {
      // 直连网关 REST：把工具映射到真实后端接口（见 backendTools.ts）。
      const result = await dispatchBackendTool(call.tool, call.arguments ?? {})
      return { result }
    }
    const res = await axios.post<McpToolResult>(
      `${this.opts.baseUrl}/mcp/tools/call`,
      call,
      { headers: this.authHeaders() }
    )
    return res.data
  }

  private authHeaders() {
    const h: Record<string, string> = { 'Content-Type': 'application/json' }
    if (this.opts.token) h['Authorization'] = `Bearer ${this.opts.token}`
    return h
  }
}
