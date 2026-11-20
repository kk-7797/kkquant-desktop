/**
 * 界面审查防回退守卫（源自 jakubkrehel/skills 的 interface-review 结论）：
 * 1. 策略行「···」必须用 el-dropdown（teleport + 键盘 + ARIA），不得退回被表格裁剪的自定义浮层；
 * 2. 新手板新增的进度条动效必须遵循 prefers-reduced-motion；
 * 3. 进度条必须有 progressbar 语义，必填标的必须有 aria-required。
 */
import { describe, it, expect } from 'vitest'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const root = resolve(__dirname, '../..')
const strategyDev = readFileSync(
  resolve(root, 'src/views/agent/StrategyDev.vue'),
  'utf-8'
)
const beginnerBoard = readFileSync(
  resolve(root, 'src/views/beginner/BeginnerBoard.vue'),
  'utf-8'
)
const backtestView = readFileSync(
  resolve(root, 'src/views/agent/BacktestView.vue'),
  'utf-8'
)

describe('界面审查守卫', () => {
  it('策略行次要操作用 el-dropdown，且不残留自定义浮层', () => {
    expect(strategyDev).toContain('<el-dropdown')
    expect(strategyDev).toContain('<el-dropdown-menu>')
    expect(strategyDev).toContain('@command="onMoreCommand"')
    // 旧实现：绝对定位浮层 + v-show 开关，会被 el-table .cell 的 overflow:hidden 裁剪
    expect(strategyDev).not.toContain('class="sd-more-menu"')
    expect(strategyDev).not.toContain('moreOpenId')
    expect(strategyDev).not.toContain('function toggleMore')
  })

  it('进度条动效在有动画偏好时才运行', () => {
    expect(beginnerBoard).toMatch(/@media \(prefers-reduced-motion: reduce\)/)
    const reduceBlock = beginnerBoard.slice(
      beginnerBoard.indexOf('@media (prefers-reduced-motion: reduce)')
    )
    expect(reduceBlock).toContain('.tb-fill')
    expect(reduceBlock).toContain('transition: none')
  })

  it('进度条带 progressbar 语义与可读口径', () => {
    const bars = beginnerBoard.match(/role="progressbar"/g) ?? []
    expect(bars.length).toBeGreaterThanOrEqual(2)
    expect(beginnerBoard).toContain('aria-valuetext')
  })

  it('必填标的带 aria-required 与 aria-invalid', () => {
    expect(backtestView).toContain(':aria-required="needSymbol"')
    expect(backtestView).toContain(':aria-invalid="symbolBlocked"')
    expect(backtestView).toContain('aria-describedby="bt-symbol-hint"')
    expect(backtestView).toContain('id="bt-symbol-hint"')
  })
})
