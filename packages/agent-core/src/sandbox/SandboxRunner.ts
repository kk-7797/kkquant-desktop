// 沙箱执行 PoC（设计 §9）：在受限作用域中执行用户策略代码的 generate_signal(csv) 函数。
// 真实环境应为 gVisor + 网络隔离 + cgroup；此处仅做作用域隔离与禁用危险全局的演示性实现，
// 用于本地校验策略代码能否产出合法信号，并作为上架前静态扫描的旁路。

const FORBIDDEN = ['require', 'import', 'process', 'globalThis', 'fetch', 'eval', 'Function']

export interface SandboxResult {
  ok: boolean
  signal?: number
  error?: string
  /** 静态扫描命中的禁用符号。 */
  blocked?: string[]
}

/** 编译后的策略：生成信号函数（可同步或异步）。 */
export interface CompiledStrategy {
  ok: boolean
  generateSignal?: (prices: number[], params: Record<string, unknown>) => number | Promise<number>
  blocked?: string[]
  error?: string
}

export function staticScan(code: string): string[] {
  const blocked: string[] = []
  for (const token of FORBIDDEN) {
    // 简单的标识符级扫描（演示用，真实环境用 AST 解析）。
    const re = new RegExp(`\\b${token}\\b`)
    if (re.test(code)) blocked.push(token)
  }
  return blocked
}

const SANDBOX_GLOBALS = {
  Math,
  console: { log: () => {}, warn: () => {} },
  JSON,
  Date
}

/**
 * 编译用户策略代码，返回可复用的 generate_signal。
 * 静态扫描 + 受限作用域（不暴露 require/process/fetch 等）。
 * 期望代码返回 `{ generate_signal }` 或函数本身。
 */
export async function compileStrategy(code: string): Promise<CompiledStrategy> {
  const blocked = staticScan(code)
  if (blocked.length) return { ok: false, blocked, error: '静态扫描命中禁用符号' }
  try {
    const factory = new Function(
      ...Object.keys(SANDBOX_GLOBALS),
      `return (async () => { ${code} })()`
    )
    const userScope = await factory(...Object.values(SANDBOX_GLOBALS))
    const fn =
      typeof userScope === 'function'
        ? userScope
        : (userScope as any)?.generate_signal
    if (typeof fn !== 'function') return { ok: false, error: '未找到 generate_signal 函数' }
    return { ok: true, generateSignal: fn }
  } catch (e) {
    return { ok: false, error: (e as Error).message }
  }
}

/** 单次信号计算（沙箱校验 / 单点测试用）。 */
export async function runStrategySignal(
  code: string,
  ctx: { prices: number[]; params: Record<string, unknown> }
): Promise<SandboxResult> {
  const compiled = await compileStrategy(code)
  if (!compiled.ok) return { ok: false, blocked: compiled.blocked, error: compiled.error }
  try {
    const signal = await compiled.generateSignal!(ctx.prices, ctx.params)
    if (typeof signal !== 'number') return { ok: false, error: 'generate_signal 返回值非数值' }
    return { ok: true, signal }
  } catch (e) {
    return { ok: false, error: (e as Error).message }
  }
}

