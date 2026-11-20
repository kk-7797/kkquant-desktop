/**
 * 工具注册表（W5-1）。
 *
 * 抽包前，工具定义在 `localTools.TOOL_DEFS`、本地执行在 `localTools.TOOLS`、
 * 网关执行在 `backendTools.dispatchBackendTool` 的 switch 里——三份东西必须手工对齐，
 * 加一个工具要改三处，而且漏改只会表现成"模型调了但没人执行"。
 *
 * 现在统一成一张表：一个工具名 → 一份 schema + 可选 local / backend 执行器。
 * - `list()` 给模型看的工具清单；
 * - `callLocal()` / `callBackend()` 按传输方式路由；
 * - `register()` 允许宿主在运行时补工具（插件、内网专有工具），不需要改内核代码；
 * - `validate()` 自检"有 schema 没执行器"和"有执行器没 schema"。
 */
import type { McpToolDef } from '../types'

export type ToolArgs = Record<string, unknown>

export interface LocalToolContext {
  store: unknown
  userId: string
}

export type LocalToolHandler = (args: ToolArgs, ctx: any) => Promise<unknown>
export type BackendToolHandler = (args: ToolArgs) => Promise<unknown>

export interface ToolRegistration {
  def: McpToolDef
  local?: LocalToolHandler
  backend?: BackendToolHandler
}

export interface ToolRegistryIssue {
  tool: string
  problem: 'missing-executor' | 'missing-schema'
}

export class ToolRegistry {
  private tools = new Map<string, ToolRegistration>()

  /** 注册/合并一个工具。同名再注册视为补执行器，schema 以最新一次为准。 */
  register(reg: ToolRegistration): void {
    const existing = this.tools.get(reg.def.name)
    this.tools.set(reg.def.name, {
      def: reg.def,
      local: reg.local ?? existing?.local,
      backend: reg.backend ?? existing?.backend,
    })
  }

  registerMany(list: ToolRegistration[]): void {
    for (const r of list) this.register(r)
  }

  has(name: string): boolean {
    return this.tools.has(name)
  }

  get(name: string): ToolRegistration | undefined {
    return this.tools.get(name)
  }

  list(): McpToolDef[] {
    return [...this.tools.values()].map((t) => t.def)
  }

  names(): string[] {
    return [...this.tools.keys()]
  }

  clear(): void {
    this.tools.clear()
  }

  async callLocal(name: string, args: ToolArgs, ctx: LocalToolContext): Promise<unknown> {
    const t = this.tools.get(name)
    if (!t) throw new Error(`UNKNOWN_TOOL:${name}`)
    if (!t.local) throw new Error(`TOOL_NOT_AVAILABLE_LOCAL:${name}`)
    return t.local(args, ctx)
  }

  async callBackend(name: string, args: ToolArgs): Promise<unknown> {
    const t = this.tools.get(name)
    if (!t) throw new Error(`UNKNOWN_TOOL:${name}`)
    if (!t.backend) throw new Error(`TOOL_NOT_AVAILABLE_BACKEND:${name}`)
    return t.backend(args)
  }

  /** 契约自检：返回不一致项；空数组表示"每个工具都有 schema + 至少一个执行器"。 */
  validate(): ToolRegistryIssue[] {
    const issues: ToolRegistryIssue[] = []
    for (const [name, t] of this.tools) {
      if (!t.def?.name) issues.push({ tool: name, problem: 'missing-schema' })
      if (!t.local && !t.backend) issues.push({ tool: name, problem: 'missing-executor' })
    }
    return issues
  }
}

export const toolRegistry = new ToolRegistry()

export function registerTool(reg: ToolRegistration): void {
  toolRegistry.register(reg)
}
