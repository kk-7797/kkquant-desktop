// Auto Mode 模型路由（设计 §8.3）。
// 决策顺序：任务分类 -> 候选过滤（能力/上下文下限）-> 按偏好排序 -> 可用性降级由 Agent 层重试。

import type { ModelConfig, TaskType } from '../types'

export type RoutePreference = 'quality' | 'cost' | 'balanced'

export interface Candidate {
  config: ModelConfig
  model: string
}

const TASK_KEYWORDS: Record<TaskType, RegExp> = {
  CODE_GEN: /策略|代码|生成|python|指标|rsi|macd|编写|实现|回测脚本/i,
  ANALYSIS: /分析|解读|优化|参数|绩效|回撤|夏普|改进|评估/i,
  LONG_CTX: /日志|很长|粘贴|全文|分析报告[\s\S]{500,}/i,
  CHAT: /是什么|怎么|为什么|解释|请问|能否|介绍/i
}

export function classifyTask(text: string): TaskType {
  const scores: Record<TaskType, number> = {
    CODE_GEN: 0,
    ANALYSIS: 0,
    LONG_CTX: 0,
    CHAT: 0
  }
  for (const t of Object.keys(TASK_KEYWORDS) as TaskType[]) {
    const m = text.match(TASK_KEYWORDS[t])
    if (m) scores[t] += m[0].length
  }
  if (text.length > 4000) scores.LONG_CTX += 100
  // 无任何关键词命中（全部 0 分）时保持默认 CHAT：
  // 此前 max 初始为 -1，0 > -1 使 CODE_GEN 成为默认分类，导致网关对话把闲聊
  // 误判为策略生成（scene=dialog 的 JSON 模式），assistant 自然语言场景无法命中。
  let best: TaskType = 'CHAT'
  let max = 0
  for (const t of Object.keys(scores) as TaskType[]) {
    if (scores[t] > max) {
      max = scores[t]
      best = t
    }
  }
  return best
}

export class ModelRouter {
  constructor(private configs: ModelConfig[]) {}

  setConfigs(configs: ModelConfig[]) {
    this.configs = configs
  }

  /** 返回按偏好排序后的候选列表（启用且具备 toolUse 能力）。 */
  select(taskType: TaskType, preference: RoutePreference): Candidate[] {
    const enabled = this.configs.filter((c) => c.enabled)
    const candidates: Candidate[] = []
    for (const cfg of enabled) {
      for (const m of cfg.models) {
        if (!m.capabilities.toolUse) continue
        // LONG_CTX 需要大上下文下限
        if (taskType === 'LONG_CTX' && m.capabilities.minContextK < 128) continue
        candidates.push({ config: cfg, model: m.id })
      }
    }
    candidates.sort((a, b) => {
      const ma = a.config.models.find((x) => x.id === a.model)!
      const mb = b.config.models.find((x) => x.id === b.model)!
      if (preference === 'quality') {
        return mb.tier - ma.tier || b.config.priority - a.config.priority
      }
      if (preference === 'cost') {
        const ca = ma.price.inputPerM + ma.price.outputPerM
        const cb = mb.price.inputPerM + mb.price.outputPerM
        return ca - cb || b.config.priority - a.config.priority
      }
      // balanced：质量/价格比（档位 / 单价和）
      const ra = ma.tier / (ma.price.inputPerM + ma.price.outputPerM + 0.01)
      const rb = mb.tier / (mb.price.inputPerM + mb.price.outputPerM + 0.01)
      return rb - ra || b.config.priority - a.config.priority
    })
    return candidates
  }
}
