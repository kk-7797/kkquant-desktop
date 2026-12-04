// 校验 src/styles/tokens.scss 仍包含下游仓库（kktrade / kkdate）依赖的设计 token。
// 目的：在源仓 CI 就拦住"改 token 名 / 删 token"，而不是等下游同步脚本或运行时才报错。
import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const file = join(root, 'src/styles/tokens.scss')

const THEMES = ['ink', 'dark', 'light']

// 与 kktrade/scripts/sync_design_tokens.py 的 DIRECT / SIZES 映射保持一致
const REQUIRED = [
  '--kk-bg-window',
  '--kk-bg-sidebar',
  '--kk-bg-content',
  '--kk-bg-card',
  '--kk-bg-card-hover',
  '--kk-bg-hover',
  '--kk-bg-nav-active',
  '--kk-border',
  '--kk-border-hover',
  '--kk-window-border',
  '--kk-text-primary',
  '--kk-text-secondary',
  '--kk-text-muted',
  '--kk-text-accent',
  '--kk-text-on-primary',
  '--kk-text-invert',
  '--kk-color-primary',
  '--kk-color-primary-50',
  '--kk-color-success',
  '--kk-color-danger',
  '--kk-color-warning',
  '--kk-icon-purple',
  '--kk-bg-button-primary-hover',
  '--kk-scroll-thumb',
  '--kk-radius-sm',
  '--kk-radius-md',
  '--kk-radius-lg',
  '--kk-radius-window',
  '--kk-button-height-sm',
  '--kk-button-height-md',
]

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '')
}

function* iterBlocks(css) {
  let index = 0
  while (index < css.length) {
    const brace = css.indexOf('{', index)
    if (brace < 0) return
    const selector = css.slice(index, brace).trim()
    let depth = 1
    let cursor = brace + 1
    while (cursor < css.length && depth > 0) {
      if (css[cursor] === '{') depth += 1
      else if (css[cursor] === '}') depth -= 1
      cursor += 1
    }
    yield { selector, body: css.slice(brace + 1, cursor - 1) }
    index = cursor
  }
}

function classify(selector) {
  const normalized = selector.replace(/"/g, "'")
  const themes = THEMES.filter(
    (theme) =>
      normalized.includes(`data-theme='${theme}'`) || normalized.includes(`html.${theme}`),
  )
  if (themes.length) return themes
  const parts = new Set(normalized.split(',').map((part) => part.trim()))
  if ([...parts].every((part) => part === ':root' || part === 'html')) return ['base']
  return []
}

const css = stripComments(readFileSync(file, 'utf8'))
const layers = { base: {}, ink: {}, dark: {}, light: {} }

for (const { selector, body } of iterBlocks(css)) {
  if (selector.startsWith('@')) continue
  const targets = classify(selector)
  if (!targets.length) continue
  for (const declaration of body.matchAll(/(--kk-[a-z0-9-]+)\s*:\s*([^;]+);/g)) {
    for (const target of targets) {
      layers[target][declaration[1]] = declaration[2].trim()
    }
  }
}

let failed = false
for (const theme of THEMES) {
  const merged = { ...layers.base, ...layers[theme] }
  const missing = REQUIRED.filter((token) => !(token in merged))
  if (missing.length) {
    failed = true
    console.error(`[tokens] ${theme} 缺少下游依赖的 token: ${missing.join(', ')}`)
  }
}

if (failed) {
  console.error('[tokens] 契约校验失败：请补齐 token，或同步修改下游映射后再改源文件')
  process.exit(1)
}

console.log(`[tokens] OK: ${REQUIRED.length} 个 token 在 ink/dark/light 三主题中均存在`)
