/**
 * M0-7 技验探针：按契约打一次同步请求，把 HTTP 状态与回执打印出来。
 *
 * 用法：
 *   node scripts/sync-probe.mjs                       # 正常场景，期望 200
 *   node scripts/sync-probe.mjs --twice               # 同 batchId 连打两次，期望第二次 duplicated
 *   node scripts/sync-probe.mjs --spoof               # 请求体塞伪造 owner_id，期望 403
 *   node scripts/sync-probe.mjs --anon                # 不带 Authorization，期望 401
 *   node scripts/sync-probe.mjs --schema=2            # 契约版本不符，期望 400 SCHEMA_MISMATCH
 *   node scripts/sync-probe.mjs --no-schema           # 不带 X-Sync-Schema 头，期望 400 NO_SCHEMA
 *   SYNC_URL=https://云侧端点 SYNC_TOKEN=<抓包拿到的 token> node scripts/sync-probe.mjs
 *
 * 环境变量：
 *   SYNC_URL    默认 http://127.0.0.1:18790
 *   SYNC_TOKEN  默认 demo-owner；本地假接收端会把裸 token（非 JWT）直接当 owner
 *   SYNC_PATH   默认 /quant/mobile/sync/batch
 *
 * 退出码：0 = 结果符合预期，1 = 不符合（可直接接进 CI 或手动技验）
 */
const args = process.argv.slice(2)
const url = (process.env.SYNC_URL || 'http://127.0.0.1:18790').replace(/\/+$/, '')
const path = process.env.SYNC_PATH || '/quant/mobile/sync/batch'
const token = process.env.SYNC_TOKEN || 'demo-owner'
const spoof = args.includes('--spoof')
const twice = args.includes('--twice')
const anon = args.includes('--anon')
const noSchema = args.includes('--no-schema')
const schemaArg = args.find((a) => a.startsWith('--schema='))
const schema = schemaArg ? schemaArg.slice('--schema='.length) : '1'

const AS_OF = process.env.SYNC_AS_OF || '2026-11-11T09:30:00+08:00'
const DEVICE = process.env.SYNC_DEVICE || 'dev-m0-7'

function makeBatch() {
  return {
    batchId: `${DEVICE}@${AS_OF}`,
    deviceId: DEVICE,
    asOf: AS_OF,
    items: [
      {
        table: 'advice',
        rowId: 'ad-m0-7',
        op: 'upsert',
        payloadHash: 'sha256:demo',
        payload: spoof
          ? { symbol: '300308', side: 'buy', qty: 100, owner_id: 'someone-else' }
          : { symbol: '300308', side: 'buy', qty: 100 },
        occurredAt: AS_OF
      }
    ]
  }
}

async function post(body) {
  const headers = {
    'Content-Type': 'application/json',
    'X-Client-Type': 'desktop'
  }
  if (!anon) headers.Authorization = `Bearer ${token}`
  if (!noSchema) headers['X-Sync-Schema'] = schema
  const resp = await fetch(`${url}${path}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body)
  })
  let json = null
  try {
    json = await resp.json()
  } catch {
    /* 允许空响应 */
  }
  return { status: resp.status, json }
}

const expected = anon ? 401 : spoof ? 403 : noSchema || schema !== '1' ? 400 : 200
const label = anon
  ? '匿名（无 Authorization）'
  : spoof
    ? '伪造 owner_id'
    : noSchema
      ? '缺 X-Sync-Schema 头'
      : schema !== '1'
        ? `契约版本 ${schema}`
        : '正常'
let ok = true

const first = await post(makeBatch())
console.log(`1) ${label} → HTTP ${first.status} ${JSON.stringify(first.json)}`)
if (first.status !== expected) {
  console.log(`   期望 HTTP ${expected}，不符`)
  ok = false
}

if (!spoof && !anon && !noSchema && schema === '1' && twice) {
  const second = await post(makeBatch())
  const dup = second.json?.duplicated ?? 0
  console.log(`2) 同 batchId 重投 → HTTP ${second.status} duplicated=${dup}`)
  if (second.status !== 200 || dup !== 1) ok = false
}

if (!ok) {
  console.error(`FAIL：期望 HTTP ${expected}，实际见上`)
  process.exit(1)
}
console.log('PASS')
