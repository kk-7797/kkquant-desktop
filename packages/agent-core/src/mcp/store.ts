// 工具服务的持久化后端抽象。
// 浏览器端用 localStorage；Node 工具服务端用 FS（见 store.fs.ts，仅服务端引入，避免被打入浏览器包）。
// 工具实现只依赖该接口，保证两端一致。
//
// 所有方法都带 userId：数据按用户隔离（多租户），远程模式下不同登录用户互不看到彼此的策略与回测。

export interface StoreBackend {
  read<T>(collection: string, id: string, userId: string): T | null
  write<T>(collection: string, id: string, value: T, userId: string): void
  list<T>(collection: string, userId: string): T[]
  /** 自增序号（用于版本号等），按 (collection, userId) 独立计数。 */
  nextSeq(collection: string, userId: string): number
}

/** 内存后端：无持久化，适合单测与内嵌本地工具执行（客户端本地模式）。 */
export class MemoryStore implements StoreBackend {
  private map = new Map<string, Map<string, unknown>>()
  private seq = new Map<string, number>()

  private col(collection: string, userId: string): Map<string, unknown> {
    const name = `${collection}:${userId}`
    let c = this.map.get(name)
    if (!c) {
      c = new Map()
      this.map.set(name, c)
    }
    return c
  }

  read<T>(collection: string, id: string, userId: string): T | null {
    return (this.col(collection, userId).get(id) as T) ?? null
  }

  write<T>(collection: string, id: string, value: T, userId: string): void {
    this.col(collection, userId).set(id, value)
  }

  list<T>(collection: string, userId: string): T[] {
    return Array.from(this.col(collection, userId).values()) as T[]
  }

  nextSeq(collection: string, userId: string): number {
    const k = `${collection}:${userId}`
    const n = (this.seq.get(k) ?? 0) + 1
    this.seq.set(k, n)
    return n
  }
}

/** 浏览器 localStorage 后端。 */
export class LocalStorageStore implements StoreBackend {
  private prefix = 'aquant:store:'

  private key(collection: string, id: string, userId: string) {
    return `${this.prefix}${collection}:${userId}:${id}`
  }

  read<T>(collection: string, id: string, userId: string): T | null {
    const raw = localStorage.getItem(this.key(collection, id, userId))
    return raw ? (JSON.parse(raw) as T) : null
  }

  write<T>(collection: string, id: string, value: T, userId: string): void {
    localStorage.setItem(this.key(collection, id, userId), JSON.stringify(value))
  }

  list<T>(collection: string, userId: string): T[] {
    const out: T[] = []
    const p = `${this.prefix}${collection}:${userId}:`
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i)
      if (k && k.startsWith(p)) {
        const raw = localStorage.getItem(k)
        if (raw) out.push(JSON.parse(raw) as T)
      }
    }
    return out
  }

  nextSeq(collection: string, userId: string): number {
    const k = `${this.prefix}__seq__${collection}:${userId}`
    const n = (Number(localStorage.getItem(k) ?? '0') || 0) + 1
    localStorage.setItem(k, String(n))
    return n
  }
}
