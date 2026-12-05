/**
 * 单机模式「本机智能体」的本地工具集（2026-11-16 拍板：A 路线 / BYOK）。
 *
 * 三条硬边界，决定了这个文件长什么样：
 * 1. **只碰本机引擎**：四个工具全部走 `@/api/modules/local`（`127.0.0.1:18788`），
 *    没有一个是云端 MCP 工具（`strategy.get_history`、`trade.place_order` 等一律不注册），
 *    所以即使模型乱发一个云端工具名，只会得到"工具不存在"，而不是悄悄打网关。
 * 2. **模型由用户自己配、自己付费**（BYOK）：本文件不涉及任何模型/额度概念，
 *    选哪个模型、花谁的钱在 `stores/agent.ts` 的 BYOK 配置里，网关配置在单机下被过滤掉。
 * 3. **只读与可复现优先**：诊断、列库、按模板生成草稿、跑本机回测——
 *    这几件事的结果都能在页面上再核对一遍，不像"下单"那样不可撤销，所以不进单机白名单。
 *
 * 注意：这里刻意不复用 `mcpClient`（它按登录态切 backend/local，backend 模式会直连网关）。
 */

import type { McpToolCall, McpToolDef, McpToolResult } from '@kk/agent-core'
import {
  aiPredict,
  diagnoseLocalRuntime,
  generateLocalStrategy,
  getLocalHealth,
  getLocalPaperSummaryTyped,
  getLocalRiskOverview,
  getLocalTraderPosition,
  getLocalTrust,
  listLocalAdvice,
  listLocalStrategies,
  listLocalStrategyTemplates,
  runLocalBacktest,
} from '@/api/modules/local'

export const LOCAL_AGENT_TOOLS: McpToolDef[] = [
  {
    name: 'local.diagnose',
    description:
      '检查本机量化引擎、数据目录、策略模板是否就绪，返回人话结论。用户问"引擎是不是挂了/为什么回测跑不了"时先调这个。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'strategy.list_local',
    description: '列出本机策略库（quant-desk 数据库，最多几百条），返回每条的 id/名称/状态/版本。',
    inputSchema: {
      type: 'object',
      properties: {
        status: { type: 'string', description: '可选：按状态过滤，如 draft/verified/simulating/live/stopped' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'strategy.draft_local',
    description:
      '用本机内置模板生成一份策略草稿（不联网、不调模型）。只支持认得出的策略族：MA 均线交叉、RSI 反转、BOLL 突破、MACD 交叉。参数由用户口述转成模板参数。',
    inputSchema: {
      type: 'object',
      properties: {
        name: { type: 'string', description: '策略名，短一点，如「5日20日均线金叉」' },
        template: {
          type: 'string',
          description: '模板键：sma_cross | rsi_reversal | boll_breakout | macd_cross | kdj_reversal',
        },
        description: { type: 'string', description: '一句话说明这个策略怎么赚钱' },
        params: { type: 'object', description: '模板参数，如 {"fast":5,"slow":20}' },
      },
      required: ['name', 'template'],
      additionalProperties: false,
    },
  },
  {
    name: 'backtest.run_local',
    description:
      '在本机引擎上跑一次单标的回测，返回指标（收益/回撤/夏普/胜率）。strategy 只认内置回测键：sma_cross（双均线，参数 fast/slow/ratio）| buy_and_hold | rsi_reversal（period/oversold/overbought）| kdj_reversal（period/k_smooth/d_smooth/j_buy/j_sell），**不是** strategy.list_local 返回的策略 id。要复现刚生成的草稿，传对应内置键并把草稿参数放进 params。',
    inputSchema: {
      type: 'object',
      properties: {
        code: { type: 'string', description: '标的代码，A股形如 600519.SH' },
        strategy: {
          type: 'string',
          description: '内置回测键：sma_cross | buy_and_hold | rsi_reversal | kdj_reversal（不是策略 id）',
        },
        count: { type: 'number', description: '回测根数，默认 500' },
        params: { type: 'object', description: '覆盖策略参数（可选）' },
      },
      required: ['code', 'strategy'],
      additionalProperties: false,
    },
  },
  // --- P3 扩展：A/B 级本机只读工具（不联网、不改文件、不下单）-------------
  {
    name: 'market.health',
    description:
      '[系统] 查看本机量化引擎健康状态：行情网关/受控端是否在线、风控模式。做任何分析前可先调它判断数据是否可用。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'position.local',
    description: '[账户] 查看本机受控端当前持仓与资金（只读）。用户问"我持仓怎么样/有多少钱"时用。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'risk.overview',
    description: '[风控] 查看当前风险总览：持仓归一化、集中度、闸门额度使用情况（只读）。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'paper.summary_local',
    description: '[账户] 查看本机模拟盘账户摘要（只读）。用户问"模拟盘怎么样"时用。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'ai.predict_local',
    description: '[分析] 用本机 ONNX 模型预测单个标的的涨跌概率与信号（只读推理，不联网）。',
    inputSchema: {
      type: 'object',
      properties: {
        symbol: { type: 'string', description: '标的代码，如 600519' },
      },
      required: ['symbol'],
      additionalProperties: false,
    },
  },
  {
    name: 'advice.list_local',
    description: '[台账] 查看本机建议台账（只读）。用户问"之前提过哪些建议/采纳率如何"时用。',
    inputSchema: {
      type: 'object',
      properties: {
        status: { type: 'string', description: '可选：按状态过滤' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'strategy.templates_local',
    description: '[系统] 列出本机内置策略模板与回测键（只读）。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
  {
    name: 'trust.status_local',
    description: '[系统] 查看本机信任阶梯等级与护栏指标（只读）。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
  },
]

/**
 * Skill 分组元数据：把工具按能力域归类，供 Agent 面板展示"技能清单"。
 * 客户端本身不做多 agent 编排，只做分组展示 + 工具执行；真正的编排在模型侧。
 */
export const LOCAL_AGENT_SKILL_GROUPS: Array<{ name: string; tools: string[] }> = [
  { name: '本机诊断', tools: ['local.diagnose', 'market.health', 'trust.status_local'] },
  { name: '行情与账户', tools: ['position.local', 'risk.overview', 'paper.summary_local'] },
  { name: '策略与回测', tools: ['strategy.list_local', 'strategy.templates_local',
      'strategy.draft_local', 'backtest.run_local'] },
  { name: '分析与台账', tools: ['ai.predict_local', 'advice.list_local'] },
]

const ALLOWED = new Set(LOCAL_AGENT_TOOLS.map((t) => t.name))

/**
 * 云端工具名 → 本机等价工具的可执行建议。
 *
 * 模型（实测 LongCat-2.5）会凭训练记忆直接调 `strategy.create_version`；
 * 只回一句"没有这个工具"它会原样再调六轮直到迭代上限。把"改用哪个、参数
 * 怎么传"写进错误里，模型下一轮就能改对。这里只给建议、不做静默改名：
 * 两者参数语义不同（create_version 传代码，draft_local 传模板），自动改写
 * 会生成一份错的策略。
 */
export function localToolHint(rawName: string): string {
  switch (rawName) {
    case 'strategy.create_version':
    case 'strategy.create':
    case 'strategy.save':
      return '要生成策略请改用 strategy.draft_local（参数 name + template: sma_cross/rsi_reversal/boll_breakout/macd_cross/kdj_reversal + params）'
    case 'strategy.list':
    case 'strategy.get_history':
      return '查看本机策略请改用 strategy.list_local'
    case 'backtest.run':
    case 'backtest.execute':
      return '回测请改用 backtest.run_local（参数 code + strategy: sma_cross/buy_and_hold/rsi_reversal/kdj_reversal）'
    case 'indicator.list':
      return '查看可用指标/模板请改用 strategy.templates_local'
    default:
      if (rawName.startsWith('market.') || rawName.startsWith('quote.')) {
        return '本机行情只读，请改用 market.health'
      }
      if (rawName.startsWith('trade.')) {
        return '本机没有下单工具；查持仓请改用 position.local，需要实盘请提示用户切到在线模式'
      }
      return ''
  }
}

/**
 * 工具名等价映射。
 * OpenAI 兼容供应商（实测 LongCat-2.5）在 tool 定义里会把「.」规范成「_」，
 * 模型照着回传 `local_diagnose`，若直接按原名查白名单会白跑一轮工具调用。
 * 这里把「点号版」和「下划线版」都映射到同一个实现。
 */
const TOOL_ALIAS = new Map<string, string>()
for (const t of LOCAL_AGENT_TOOLS) {
  TOOL_ALIAS.set(t.name, t.name)
  TOOL_ALIAS.set(t.name.replace(/\./g, '_'), t.name)
}

/** 与 MCPClient 同形状的最小实现：只认这四个工具，别的一律报"不存在"。 */
export const localAgentMcp = {
  async listTools(): Promise<McpToolDef[]> {
    return LOCAL_AGENT_TOOLS
  },
  async callTool(call: McpToolCall): Promise<McpToolResult> {
    const rawName = String(call.tool || '')
    const name = TOOL_ALIAS.get(rawName) ?? rawName
    if (!ALLOWED.has(name)) {
      // 明确说"不存在 + 该改用什么"，而不是去试云端：模型会据此改用本机工具，
      // 而不是反复重试同一个云端工具名（实测重试 6 轮）。
      const hint = localToolHint(rawName)
      const tail = hint ? `${hint}。` : ''
      throw new Error(`单机模式没有工具 ${rawName}。${tail}本机可用：${[...ALLOWED].join('、')}`)
    }
    const args = (call.arguments ?? {}) as Record<string, unknown>
    switch (name) {
      case 'local.diagnose':
        return { result: { summary: await diagnoseLocalRuntime() } }
      case 'strategy.list_local': {
        const status = typeof args.status === 'string' && args.status ? args.status : undefined
        const r = await listLocalStrategies(status ? { status } : {})
        return { result: { count: r.count, items: r.items } }
      }
      case 'strategy.draft_local': {
        const r = await generateLocalStrategy({
          name: String(args.name ?? '未命名策略'),
          template: String(args.template ?? ''),
          description: typeof args.description === 'string' ? args.description : undefined,
          params: (args.params as Record<string, unknown> | undefined) ?? undefined,
        })
        return { result: r }
      }
      case 'backtest.run_local': {
        const r = await runLocalBacktest({
          code: String(args.code ?? ''),
          strategy: String(args.strategy ?? ''),
          count: typeof args.count === 'number' ? args.count : 500,
          params: (args.params as Record<string, unknown> | undefined) ?? undefined,
        })
        return { result: r }
      }
      // --- P3 扩展：A/B 级本机只读工具 -----------------------------------
      case 'market.health':
        return { result: await getLocalHealth() }
      case 'position.local':
        return { result: { position: await getLocalTraderPosition() } }
      case 'risk.overview':
        return { result: await getLocalRiskOverview() }
      case 'paper.summary_local':
        return { result: await getLocalPaperSummaryTyped() }
      case 'ai.predict_local':
        return { result: await aiPredict({ code: String(args.symbol ?? args.code ?? '') }) }
      case 'advice.list_local': {
        const status = typeof args.status === 'string' && args.status ? args.status : undefined
        return { result: await listLocalAdvice(status ? { status } : {}) }
      }
      case 'strategy.templates_local':
        return { result: await listLocalStrategyTemplates() }
      case 'trust.status_local':
        return { result: await getLocalTrust() }
      default:
        throw new Error(`单机模式没有工具 ${name}`)
    }
  },
}
