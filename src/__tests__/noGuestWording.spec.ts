/**
 * 口径守卫：用户可见的文案里不许再出现"游客"。
 *
 * 为什么要有这条：改名是 12 项里最容易"改了一半"的——模板改完了，某条
 * `ElMessage.success` 的拼接字符串还写着"已导入 N 条游客数据"，用户一眼就看见
 * 两套说法并存。上一轮实际就漏了 Layout 里的这条 toast。
 *
 * 做法：遍历 src 下所有 .vue / .ts，**先剥掉注释**（注释里的历史说明允许保留，
 * 那些是给维护者看的），再看正文里还有没有"游客"。这样既能抓住漏改的文案，
 * 又不会逼着以后把每句历史注释都改掉。
 */
import { describe, it, expect } from 'vitest'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'

const ROOT = join(process.cwd(), 'src')
const SKIP_DIRS = new Set(['__tests__', 'node_modules'])
const SKIP_FILES = new Set(['components.d.ts'])

function walk(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    if (statSync(full).isDirectory()) {
      if (SKIP_DIRS.has(name)) continue
      walk(full, out)
    } else if (/\.(vue|ts)$/.test(name) && !SKIP_FILES.has(name)) {
      out.push(full)
    }
  }
  return out
}

/** 剥注释：块注释 / HTML 注释 / 行注释（行注释只在"前面是空白或开头"时剥，避免咬掉 URL 里的 //） */
function stripComments(text: string): string {
  return text
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/(^|\s)\/\/[^\n]*/g, '$1')
}

describe('用户可见文案不再出现"游客"', () => {
  const files = walk(ROOT)

  it('扫描范围足够大（防止遍历失效导致这条空跑）', () => {
    expect(files.length).toBeGreaterThan(100)
  })

  it('所有 .vue / .ts 的正文（去掉注释后）不含"游客"', () => {
    const offenders: string[] = []
    for (const file of files) {
      const code = stripComments(readFileSync(file, 'utf8'))
      if (code.includes('游客')) {
        const line = code.split(/\r?\n/).findIndex((l) => l.includes('游客')) + 1
        offenders.push(`${file.replace(process.cwd() + '\\', '')}:${line}`)
      }
    }
    expect(offenders).toEqual([])
  })

  it('Toast / 弹窗标题这类拼接字符串用"单机模式"表述', () => {
    // 这条 toast 在 1.0.30 从 Layout 搬进了 composable（设置页复用同一个导入流程），
    // 断言跟着文案的实际归属走，而不是盯死某个文件。
    const layout = stripComments(readFileSync(join(ROOT, 'views', 'Layout.vue'), 'utf8'))
    expect(layout).not.toContain('游客')
    const adopt = stripComments(readFileSync(join(ROOT, 'composables', 'useGuestDataAdopt.ts'), 'utf8'))
    expect(adopt).toContain('单机模式数据')
    expect(adopt).not.toContain('游客')
  })
})
