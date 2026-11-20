/**
 * M0-7 本地假接收端：模拟云端 `/quant/mobile/sync/batch`
 *
 * 目的不是"返回 200 就完事"，而是把三条云端必须成立的规则先在本地做出来，
 * 让技验脚本能真的触发它们：
 *   1. 归属从 Bearer token 派生（JWT payload 的 sub/uid，或 token 本身当 owner）；
 *   2. 请求体里带 owner_id 且与 token 不符 → 403（伪造越权）；
 *   3. 同 (owner, batchId) 重复提交 → duplicated 累加，不重复入库。
 *
 * 用法：node scripts/mock-sync-receiver.mjs [port]
 * 健康检查：GET /health
 */
import { createServer } from 'node:http'

const PORT = Number(process.argv[2] || 18790)

/** 见过的 batchId → 次数，用来演示幂等 */
const seen = new Map()

function deriveOwner(authorization) {
  if (!authorization || !authorization.startsWith('Bearer ')) return null
  const token = authorization.slice(7).trim()
  if (!token) return null
  const parts = token.split('.')
  if (parts.length === 3) {
    try {
      const payload = JSON.parse(Buffer.from(parts[1], 'base64url').toString('utf8'))
      return payload.sub || payload.uid || payload.userId || null
    } catch {
      return null
    }
  }
  return token
}

/** 任意深度查找 owner_id（只看这一个键，避免把业务字段 owner 误判） */
function findOwnerId(value, path = '$') {
  if (Array.isArray(value)) {
    for (let i = 0; i < value.length; i += 1) {
      const hit = findOwnerId(value[i], `${path}[${i}]`)
      if (hit) return hit
    }
    return null
  }
  if (!value || typeof value !== 'object') return null
  for (const [k, v] of Object.entries(value)) {
    if (k === 'owner_id' || k === 'ownerId') return { value: v, path: `${path}.${k}` }
    const hit = findOwnerId(v, `${path}.${k}`)
    if (hit) return hit
  }
  return null
}

function send(res, status, body) {
  const text = JSON.stringify(body)
  res.writeHead(status, { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(text) })
  res.end(text)
}

const server = createServer((req, res) => {
  if (req.method === 'GET' && req.url === '/health') {
    return send(res, 200, { ok: true, batches: seen.size })
  }
  if (!(req.method === 'POST' && req.url === '/quant/mobile/sync/batch')) {
    return send(res, 404, { ok: false, msg: 'not found' })
  }

  let chunks = ''
  req.on('data', (c) => {
    chunks += c
  })
  req.on('end', () => {
    const auth = req.headers.authorization
    const owner = deriveOwner(auth)
    if (!owner) {
      console.log(`[401] Authorization=${auth ? '无法解析' : '缺失'}，匿名推送不得落库`)
      return send(res, 401, { code: 'NO_TOKEN', msg: '缺少或无法解析 Bearer token' })
    }

    let body
    try {
      body = JSON.parse(chunks || '{}')
    } catch {
      return send(res, 400, { code: 'BAD_JSON', msg: '请求体不是合法 JSON' })
    }

    // 规则 2：请求体不得携带归属；带了就必须与 token 一致，否则判越权
    const spoof = findOwnerId(body)
    if (spoof) {
      if (String(spoof.value) !== String(owner)) {
        console.log(`[403] ${spoof.path}=${spoof.value} 与 token owner=${owner} 不一致`)
        return send(res, 403, {
          code: 'OWNER_MISMATCH',
          msg: `请求体 ${spoof.path} 与登录归属不一致`,
          owner
        })
      }
      console.log(`[400] ${spoof.path} 与 token 一致，但客户端不该发送归属字段`)
      return send(res, 400, { code: 'OWNER_IN_BODY', msg: '归属字段应由服务端派生，客户端不得携带' })
    }

    if (!body.batchId || !Array.isArray(body.items)) {
      return send(res, 422, { code: 'INVALID_BATCH', msg: 'batchId 与 items 必填' })
    }

    // 规则 4：契约版本随 X-Sync-Schema 头走；缺头或版本不符一律拒收
    const schema = req.headers['x-sync-schema']
    if (!schema) {
      console.log(`[400] 缺少 X-Sync-Schema 头 batch=${body.batchId}`)
      return send(res, 400, { code: 'NO_SCHEMA', msg: '必须携带 X-Sync-Schema 头' })
    }
    if (String(schema) !== '1') {
      console.log(`[400] X-Sync-Schema=${schema} 与期望 1 不符 batch=${body.batchId}`)
      return send(res, 400, { code: 'SCHEMA_MISMATCH', msg: `不支持的契约版本 ${schema}，当前只接受 1`, expect: '1' })
    }

    // 规则 3：同 (owner, batchId) 去重
    const key = `${owner}:${body.batchId}`
    const hits = (seen.get(key) || 0) + 1
    seen.set(key, hits)
    const duplicated = hits > 1 ? body.items.length : 0
    const accepted = hits > 1 ? 0 : body.items.length
    console.log(`[200] owner=${owner} batch=${body.batchId} items=${body.items.length} 第 ${hits} 次`)

    return send(res, 200, {
      accepted,
      duplicated,
      serverAsOf: new Date().toISOString(),
      owner,
      schema: req.headers['x-sync-schema'] || null
    })
  })
})

server.listen(PORT, '127.0.0.1', () => {
  console.log(`mock sync receiver listening on http://127.0.0.1:${PORT}/quant/mobile/sync/batch`)
})
