/**
 * 设置页「本机运行环境」文案守卫（2026-11-28 深度测试）。
 *
 * 走查实测：health 已回来、Python/依赖还在探测时，左侧标签写「就绪」、
 * 右侧详情写「正在检测 Python 与依赖…」，同一行自相矛盾。
 * 口径：探测没出结论前，标签一律「检测中…」，详情写清「引擎已响应 + 在查什么」。
 */
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'

const source = readFileSync(
  resolve(__dirname, '../views/agent/Settings.vue'),
  'utf-8'
)

describe('设置页运行环境文案', () => {
  it('Python 未探测回来时桌面端不盖章「就绪」，网页端不卡在「检测中…」', () => {
    const tone = source.slice(source.indexOf('const runtimeTone'), source.indexOf('const runtimeLabel'))
    // 桌面端：探测没结论 → muted（「检测中…」）
    expect(tone).toContain("return 'muted'")
    // 网页端（D-05）：没有 Tauri 命令，探测永远返回 null，不能一直显示「检测中…」
    expect(tone).toContain("if (!desktopShell) return health.value.ok ? 'ok' : 'warn'")
  })

  it('详情说明「引擎已响应」而不是只写「正在检测」', () => {
    expect(source).toContain("'引擎已响应 · 正在检测 Python 与依赖…'")
    expect(source).not.toContain("return '正在检测 Python 与依赖…'")
  })

  it('网页端把「读不到解释器信息」说清楚，不让人干等', () => {
    expect(source).toContain('网页端读不到 Python / venv 信息')
  })
})
