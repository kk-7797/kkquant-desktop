// 2026-12-12 三端联调：策略公共数据接口一致性/并发回归。
// 仅创建 AUTO_QA_* 临时数据，并在 finally 中删除。
const BASE = process.env.GATEWAY_URL || 'http://100.115.186.85:9999';
const USERNAME = process.env.QA_USERNAME || 'admin';
const PASSWORD = process.env.QA_PASSWORD || 'admin123';
const STAMP = new Date().toISOString().replace(/[-:T.Z]/g, '').slice(0, 14);
const NAME = `AUTO_QA_${STAMP}`;
const CODE = `AUTO_QA_${STAMP}`;
const DEV_NAME = `AUTO_DEV_${STAMP}`;
const DEV_CODE = `AUTO_DEV_${STAMP}`;

const results = {
  base: BASE,
  startedAt: new Date().toISOString(),
  checks: [],
  createdIds: [],
  cleanup: [],
  passed: false,
};

function record(name, ok, details = {}) {
  results.checks.push({ name, ok, ...details, at: new Date().toISOString() });
  if (!ok) console.error(`FAIL ${name}`, JSON.stringify(details));
  else console.log(`PASS ${name}`);
}

async function request(path, options = {}) {
  const url = path.startsWith('http') ? path : `${BASE}${path}`;
  const res = await fetch(url, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    signal: AbortSignal.timeout(20000),
  });
  const text = await res.text();
  let body = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = text; }
  return { status: res.status, body, text };
}

function bizCode(resp) {
  return resp?.body?.code ?? null;
}

function isConflict(resp) {
  return resp.status === 409 || bizCode(resp) === 409;
}

function findRecord(page, idOrName) {
  const records = page?.data?.records || page?.data?.list || page?.data || [];
  if (!Array.isArray(records)) return null;
  return records.find((x) => String(x.strategyId ?? x.id) === String(idOrName)
    || x.strategyName === idOrName || x.strategyCode === idOrName) || null;
}

async function login() {
  const resp = await request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username: USERNAME, password: PASSWORD }),
  });
  if (resp.status !== 200 || bizCode(resp) !== 200 || !resp.body?.data?.token) {
    throw new Error(`登录失败: ${resp.status} ${resp.text}`);
  }
  return resp.body.data.token;
}

async function getStrategy(token, id) {
  return request(`/quant/strategy/${id}`, { headers: { Authorization: `Bearer ${token}` } });
}

async function listStrategy(token, name, fresh = 0) {
  const qs = new URLSearchParams({ pageNum: '1', pageSize: '20', name, fresh: String(fresh) });
  return request(`/quant/strategy/list?${qs}`, { headers: { Authorization: `Bearer ${token}` } });
}

async function deleteStrategy(token, id) {
  return request(`/quant/strategy/${id}`, {
    method: 'DELETE',
    headers: { Authorization: `Bearer ${token}` },
  });
}

async function run() {
  try {
  const unauth = await request('/quant/strategy/list?pageNum=1&pageSize=1');
  record('未认证访问策略列表被拒绝', unauth.status === 401 || bizCode(unauth) === 401, {
    status: unauth.status, code: bizCode(unauth),
  });

  const token = await login();
  record('admin 登录获取 token', Boolean(token), { userId: 1 });

  // 1. 通用策略 CRUD + 缓存
  const create = await request('/quant/strategy', {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      strategyName: NAME,
      strategyCode: CODE,
      strategyType: 'SINGLE',
      market: 'A',
      status: 'DRAFT',
      description: '初始描述',
      strategySource: "print('ok')",
    }),
  });
  const id = create.body?.data;
  results.createdIds.push(id);
  record('创建策略成功', create.status === 200 && bizCode(create) === 200 && id, {
    status: create.status, code: bizCode(create), id, body: create.body,
  });

  const list = await listStrategy(token, NAME, 1);
  const listed = findRecord(list.body, id);
  record('fresh=1 列表可按名称检索', list.status === 200 && Boolean(listed), {
    status: list.status, code: bizCode(list), id, found: Boolean(listed),
  });

  const detail0 = await getStrategy(token, id);
  const version0 = detail0.body?.data?.version;
  record('详情返回初始版本', detail0.status === 200 && version0 === 0, {
    status: detail0.status, version: version0, body: detail0.body,
  });

  // 2. 同版本并发更新：一个成功，一个 409，且只有一个描述落库
  const payloadA = {
    strategyId: id, strategyName: NAME, strategyCode: CODE, version: version0,
    description: '并发更新A', strategySource: "print('A')",
  };
  const payloadB = {
    strategyId: id, strategyName: NAME, strategyCode: CODE, version: version0,
    description: '并发更新B', strategySource: "print('B')",
  };
  const [a, b] = await Promise.all([
    request('/quant/strategy', { method: 'PUT', headers: { Authorization: `Bearer ${token}` }, body: JSON.stringify(payloadA) }),
    request('/quant/strategy', { method: 'PUT', headers: { Authorization: `Bearer ${token}` }, body: JSON.stringify(payloadB) }),
  ]);
  const successCount = [a, b].filter((r) => r.status === 200 && bizCode(r) === 200).length;
  const conflictCount = [a, b].filter(isConflict).length;
  record('同版本并发更新恰好一个成功、一个 409', successCount === 1 && conflictCount === 1, {
    a: { status: a.status, code: bizCode(a), msg: a.body?.msg },
    b: { status: b.status, code: bizCode(b), msg: b.body?.msg },
  });

  const detail1 = await getStrategy(token, id);
  const winnerDesc = detail1.body?.data?.description;
  const version1 = detail1.body?.data?.version;
  const winnerOk = (winnerDesc === '并发更新A' || winnerDesc === '并发更新B')
    && version1 === version0 + 1;
  record('并发后仅保留获胜描述且版本递增', winnerOk, {
    description: winnerDesc, version: version1, expectedVersion: version0 + 1,
  });

  // 3. 过期版本拒绝，且不写入
  const stale = await request('/quant/strategy', {
    method: 'PUT',
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      strategyId: id, strategyName: NAME, strategyCode: CODE, version: version0,
      description: '过期版本不应写入', strategySource: "print('stale')",
    }),
  });
  record('过期版本更新返回 409', isConflict(stale), {
    status: stale.status, code: bizCode(stale), msg: stale.body?.msg,
  });
  const detailStale = await getStrategy(token, id);
  record('过期版本描述未覆盖当前数据', detailStale.body?.data?.description === winnerDesc, {
    description: detailStale.body?.data?.description, winnerDesc,
  });

  // 4. 当前版本更新成功
  const current = await request('/quant/strategy', {
    method: 'PUT',
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      strategyId: id, strategyName: NAME, strategyCode: CODE, version: version1,
      description: '当前版本更新', strategySource: "print('current')",
    }),
  });
  record('当前版本更新成功并递增', current.status === 200 && bizCode(current) === 200, {
    status: current.status, code: bizCode(current), body: current.body,
  });
  const detail2 = await getStrategy(token, id);
  record('更新后详情与缓存列表一致', detail2.body?.data?.description === '当前版本更新'
    && detail2.body?.data?.version === version1 + 1, {
    description: detail2.body?.data?.description, version: detail2.body?.data?.version,
  });
  const cachedList = await listStrategy(token, NAME, 0);
  const cachedRecord = findRecord(cachedList.body, id);
  record('写后默认缓存列表立即反映新描述', cachedRecord?.description === '当前版本更新', {
    found: Boolean(cachedRecord), description: cachedRecord?.description,
  });

  // 5. 无 version 旧调用兼容（服务端仍可更新；版本由 MyBatis/服务端推进）
  const legacy = await request('/quant/strategy', {
    method: 'PUT',
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      strategyId: id, strategyName: NAME, strategyCode: CODE,
      description: '无版本兼容更新', strategySource: "print('legacy')",
    }),
  });
  record('不带 version 的旧客户端调用兼容', legacy.status === 200 && bizCode(legacy) === 200, {
    status: legacy.status, code: bizCode(legacy), msg: legacy.body?.msg,
  });

  // 6. 开发工作台真实保存链路
  const devCreate = await request('/quant/devstudio/strategy/save', {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      strategyName: DEV_NAME, strategyCode: DEV_CODE, description: '工作台初始',
      strategySource: "print('dev')",
    }),
  });
  const devId = devCreate.body?.data;
  results.createdIds.push(devId);
  record('工作台创建策略成功', devCreate.status === 200 && bizCode(devCreate) === 200 && devId, {
    status: devCreate.status, code: bizCode(devCreate), id: devId, body: devCreate.body,
  });
  const devDetail0 = await getStrategy(token, devId);
  const devVersion0 = devDetail0.body?.data?.version;
  const devStale = await request('/quant/devstudio/strategy/save', {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      strategyId: devId, strategyName: DEV_NAME, strategyCode: DEV_CODE, version: devVersion0 + 1,
      description: '工作台过期保存', strategySource: "print('stale-dev')",
    }),
  });
  record('工作台过期版本保存返回 409', isConflict(devStale), {
    status: devStale.status, code: bizCode(devStale), msg: devStale.body?.msg,
  });
  const devDetailStale = await getStrategy(token, devId);
  record('工作台过期保存未写入', devDetailStale.body?.data?.description === '工作台初始', {
    description: devDetailStale.body?.data?.description,
  });
  const devCurrent = await request('/quant/devstudio/strategy/save', {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      strategyId: devId, strategyName: DEV_NAME, strategyCode: DEV_CODE, version: devVersion0,
      description: '工作台当前版本保存', strategySource: "print('current-dev')",
    }),
  });
  record('工作台当前版本保存成功', devCurrent.status === 200 && bizCode(devCurrent) === 200, {
    status: devCurrent.status, code: bizCode(devCurrent), body: devCurrent.body,
  });
  const devDetail1 = await getStrategy(token, devId);
  record('工作台保存后版本递增且描述落库', devDetail1.body?.data?.description === '工作台当前版本保存'
    && devDetail1.body?.data?.version === devVersion0 + 1, {
    description: devDetail1.body?.data?.description, version: devDetail1.body?.data?.version,
  });

  // 7. 删除与删除后查询
  for (const targetId of [id, devId]) {
    if (!targetId) continue;
    const del = await deleteStrategy(token, targetId);
    results.cleanup.push({ id: targetId, status: del.status, code: bizCode(del) });
    const after = await getStrategy(token, targetId);
    const notFoundMessage = /不存在|已删除|已被删除/.test(after.body?.msg || '');
    const gone = after.status === 404 || bizCode(after) === 404
      || (after.status === 200 && after.body?.data == null)
      || (after.status === 200 && bizCode(after) !== 200)
      || (after.status === 400 && notFoundMessage);
    record(`策略 ${targetId} 删除后不可查询`, del.status === 200 && gone, {
      deleteStatus: del.status, deleteCode: bizCode(del),
      getStatus: after.status, getCode: bizCode(after), body: after.body,
      notFoundSemantic: after.status === 400 && notFoundMessage ? 'HTTP 400/code=400，建议资源不存在使用 404' : undefined,
    });
  }

  results.passed = results.checks.every((c) => c.ok);
} catch (error) {
  results.fatal = { message: error?.message, stack: error?.stack };
  results.passed = false;
} finally {
  // 兜底清理：即使断言失败也尝试删除已创建数据。
  const token = await login().catch(() => null);
  if (token) {
    for (const targetId of results.createdIds) {
      if (!targetId || results.cleanup.some((x) => String(x.id) === String(targetId))) continue;
      const del = await deleteStrategy(token, targetId).catch((e) => ({ error: e.message }));
      results.cleanup.push({ id: targetId, fallback: true, status: del.status, code: bizCode(del) });
    }
  }
  results.finishedAt = new Date().toISOString();
  const fs = await import('node:fs');
  const out = new URL('./evidence/api-consistency-regression.json', import.meta.url);
  fs.writeFileSync(out, JSON.stringify(results, null, 2), 'utf8');
  console.log(`\nSUMMARY passed=${results.passed} checks=${results.checks.length}`);
  process.exit(results.passed ? 0 : 1);
  }
}

await run();
