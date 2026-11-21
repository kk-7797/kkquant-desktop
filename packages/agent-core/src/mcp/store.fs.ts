// Node FS 后端（仅 quant-tool-server 引入，避免被打入浏览器包）。
// 使用 createRequire 在 ESM 中加载 node:fs / node:path。

import { createRequire } from 'node:module'
import type { StoreBackend } from './store'

export class FsStore implements StoreBackend {
  private dir: string
  private req = createRequire(import.meta.url)
  private fs = this.req('node:fs')
  private path = this.req('node:path')

  constructor(dir: string) {
    this.dir = dir
    this.fs.mkdirSync(this.path.join(this.dir, 'coll'), { recursive: true })
  }

  // 用户隔离：每个 userId 一个子目录。好处：
  // 1) token 携带的用户名/邮箱不会直接出现在文件名里（避免隐私/特殊字符问题）；
  // 2) 规避 Windows 文件名非法字符（: / \ 等），比把 userId 拼进文件名更稳妥。
  private userDir(userId: string) {
    // 控制字符必须过滤掉，正则里显式写 \x00-\x1f 是有意的
    // eslint-disable-next-line no-control-regex
    const safe = userId.replace(/[<>:"/\\|?*\x00-\x1f]/g, '_')
    const d = this.path.join(this.dir, 'coll', safe)
    this.fs.mkdirSync(d, { recursive: true })
    return d
  }

  private file(collection: string, id: string, userId: string) {
    return this.path.join(this.userDir(userId), `${collection}__${id}.json`)
  }

  private seqFile(collection: string, userId: string) {
    return this.path.join(this.userDir(userId), `__seq__${collection}.json`)
  }

  read<T>(collection: string, id: string, userId: string): T | null {
    try {
      return JSON.parse(this.fs.readFileSync(this.file(collection, id, userId), 'utf-8')) as T
    } catch {
      return null
    }
  }

  write<T>(collection: string, id: string, value: T, userId: string): void {
    this.fs.writeFileSync(this.file(collection, id, userId), JSON.stringify(value, null, 2))
  }

  list<T>(collection: string, userId: string): T[] {
    const dir = this.userDir(userId)
    if (!this.fs.existsSync(dir)) return []
    return this.fs
      .readdirSync(dir)
      .filter((f: string) => f.startsWith(`${collection}__`))
      .map((f: string) => JSON.parse(this.fs.readFileSync(this.path.join(dir, f), 'utf-8')) as T)
  }

  nextSeq(collection: string, userId: string): number {
    let n = 1
    try {
      n = (JSON.parse(this.fs.readFileSync(this.seqFile(collection, userId), 'utf-8')).n ?? 0) + 1
    } catch {
      n = 1
    }
    this.fs.writeFileSync(this.seqFile(collection, userId), JSON.stringify({ n }))
    return n
  }
}
