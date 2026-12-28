/**
 * P3-1 防回退：@kk/agent-core 的 kkquant 副本必须与 kkquant 侧 lock 一致。
 *
 * 真源在 wangz/packages/agent-core/src（跨仓，由 wangz 的
 * scripts/sync_agent_core.py 同步）；本测试在 kkquant 单独检出时兜底，
 * 防止副本被手改导致与真源漂移。
 */
import { createHash } from 'node:crypto'
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs'
import { join, relative, resolve, sep } from 'node:path'
import { describe, expect, it } from 'vitest'

const ROOT = resolve(__dirname, '../..')
const PKG_DIR = join(ROOT, 'packages', 'agent-core')
const SRC_DIR = join(PKG_DIR, 'src')
const LOCK_FILE = join(PKG_DIR, 'agent-core-sync.lock.json')

function walk(dir: string): string[] {
  const out: string[] = []
  for (const name of readdirSync(dir)) {
    const full = join(dir, name)
    if (statSync(full).isDirectory()) out.push(...walk(full))
    else out.push(full)
  }
  return out
}

function sha256(path: string): string {
  // 与 wangz scripts/sync_agent_core.py 一致：规范化换行（CRLF→LF）后再哈希
  const text = readFileSync(path, 'utf-8').replace(/\r\n/g, '\n')
  return createHash('sha256').update(Buffer.from(text, 'utf-8')).digest('hex')
}

describe('agent-core 副本 lock 校验', () => {
  it('lock 文件存在，且文件清单与 src 一致', () => {
    expect(existsSync(LOCK_FILE)).toBe(true)
    const lock = JSON.parse(readFileSync(LOCK_FILE, 'utf-8'))
    const actual = walk(SRC_DIR)
      .map((p) => relative(SRC_DIR, p).split(sep).join('/'))
      .sort()
    expect(Object.keys(lock.files).sort()).toEqual(actual)
  })

  it('每个副本文件的 sha256 与 lock 一致（未被手改）', () => {
    const lock = JSON.parse(readFileSync(LOCK_FILE, 'utf-8'))
    for (const [rel, expected] of Object.entries<string>(lock.files)) {
      const actual = sha256(join(SRC_DIR, rel))
      expect(`${rel}:${actual}`).toBe(`${rel}:${expected}`)
    }
  })
})
