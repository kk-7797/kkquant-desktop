/**
 * 本机库归属上下文（唯一写入口）。
 *
 * quant-desk 的「单机数据」与「账号数据」共用一个 quant_desk.sqlite3，本地请求必须
 * 带 `X-Owner-Scope`，否则账号侧的建议/策略会落成单机行，表现为
 * 「工作台永远空、退出登录后反而看到自己的数据」。
 *
 * 为什么单独一个模块：写入方只有 `stores/user.ts`（模式切换、登录、退出都走它），
 * `api/modules/local.ts` 只读。若让页面各自 `setLocalOwnerContext`，多一处调用就会
 * 多一种漂移可能（Layout 与 store 先后写，首屏请求就可能带错归属）。
 *
 * 值域（对外/线上）：`STANDALONE`（单机模式，无需账号）/ `ACCOUNT`（在线模式，已登录）。
 * 本机服务侧沿用 `GUEST` / `PERSON` 作为存储值，映射集中在 `quant_desk/local/scope.py`，
 * 前端只发新值。
 */
export type OwnerScope = 'STANDALONE' | 'ACCOUNT'

export interface OwnerContext {
  scope: OwnerScope
  /** 仅 ACCOUNT 有值；STANDALONE 恒为空串 */
  id: string
}

let current: OwnerContext = { scope: 'STANDALONE', id: '' }

/** 只应由 stores/user.ts 调用 */
export function setOwnerContext(scope: OwnerScope, id = ''): void {
  current = { scope, id: scope === 'ACCOUNT' ? id || '' : '' }
}

export function getOwnerContext(): OwnerContext {
  return { ...current }
}

/**
 * 线上请求头。单机模式不带归属头（与本机服务的「默认即单机」一致）；
 * 账号模式必须带 scope + id，否则服务端会按单机行读写。
 */
export function ownerHeaders(): Record<string, string> {
  if (current.scope !== 'ACCOUNT') return {}
  return { 'X-Owner-Scope': 'ACCOUNT', 'X-Owner-Id': current.id }
}
