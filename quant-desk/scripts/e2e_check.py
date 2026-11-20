"""端到端自检：用一个「模拟 guling-trader 受控端」跑通整条链路。

验证四个真正会出事的点：
  A. client_order_id 严格符合 guling-trader 的 UUID v7 正则（不符会被直接拒单）
  B. 风控闸门在 dry_run 下拦截下单，且**不向受控端发任何帧**
  C. relay 握手（pair_init → pair_pending → bind_ok）与 RPC 往返正确
  D. 受控端回执里的 contract v2 信封被原样搬运（status/code/data 不丢字段）

用法::

    python -m uvicorn quant_desk.api.app:app --port 18788   # 另开一个终端
    python scripts/e2e_check.py
"""
from __future__ import annotations

import asyncio
import json
import re
import sys

import httpx
import websockets

API = "http://127.0.0.1:18788"
WS_URL = "ws://127.0.0.1:18788/api/trader-tunnel"

# 与 guling-trader dispatcher_constants.CLIENT_ORDER_ID_PATTERN 一致
COID_RE = re.compile(
    r"^gl-[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")

_PASS, _FAIL = "  [PASS]", "  [FAIL]"
_results: list[bool] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    _results.append(ok)
    print(f"{_PASS if ok else _FAIL} {name}" + (f" — {detail}" if detail else ""))


def envelope_ok(data: dict | None = None) -> dict:
    return {"status": "succeed", "code": "ok", "data": data or {},
            "error": None, "contract_version": "2"}


async def mock_trader(received_calls: list[dict], ready: asyncio.Event) -> None:
    """伪装成 guling-trader：完成握手，并对收到的 call 帧回 reply。"""
    async with websockets.connect(WS_URL) as ws:
        await ws.send(json.dumps({
            "type": "hello", "mode": "pair_init", "device_id": "mock-device-001",
            "user_id": "e2e", "tenant_id": "default", "client_ver": "0.8.0",
        }))

        frames = []
        # 握手应答：pair_pending → bind_ok（本机自动配对）
        for _ in range(2):
            frames.append(json.loads(await asyncio.wait_for(ws.recv(), 10)))
        types = [f.get("type") for f in frames]
        check("C1 握手收到 pair_pending + bind_ok",
              types == ["pair_pending", "bind_ok"], f"实际 {types}")
        if types[:1] != ["pair_pending"]:
            return

        ready.set()
        async for raw in ws:
            frame = json.loads(raw)
            if frame.get("type") != "call":
                continue
            received_calls.append(frame)
            method = frame.get("method")
            if method == "balance":
                result = envelope_ok({"总资产": "1234567.89", "可用金额": "987654.32"})
            elif method == "position":
                result = envelope_ok({"positions": [
                    {"证券代码": "600000", "证券名称": "浦发银行",
                     "持仓数量": "1000", "成本价": "8.500"}]})
            else:
                result = envelope_ok({"echo": method})
            await ws.send(json.dumps({"type": "reply", "id": frame.get("id"),
                                      "ok": True, "result": result}))


async def main() -> int:
    # --- A. client_order_id -------------------------------------------------
    sys.path.insert(0, "src")
    from quant_desk.clients.trader import new_client_order_id

    ids = [new_client_order_id() for _ in range(10000)]
    bad = [i for i in ids if not COID_RE.match(i)]
    check("A1 client_order_id 符合 guling-trader UUIDv7 正则",
          not bad, f"样本 {ids[0]}，不匹配 {len(bad)}")
    check("A2 client_order_id 唯一", len(set(ids)) == len(ids))

    # --- 服务可达性 ---------------------------------------------------------
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            health = (await c.get(f"{API}/api/health")).json()
    except Exception as exc:
        print(f"\n无法连接 {API}：{exc}\n请先启动：uvicorn quant_desk.api.app:app --port 18788")
        return 1
    print(f"\n当前风控：dry_run={health['risk']['dry_run']}")

    # --- C/D. 握手 + RPC ----------------------------------------------------
    received: list[dict] = []
    ready = asyncio.Event()
    task = asyncio.create_task(mock_trader(received, ready))
    try:
        await asyncio.wait_for(ready.wait(), 10)
    except TimeoutError:
        check("C0 受控端握手完成", False, "超时")
        task.cancel()
        return 1

    async with httpx.AsyncClient(timeout=15) as c:
        h = (await c.get(f"{API}/api/health")).json()
        check("C2 受控端已注册为在线", h["trader"]["online"] is True,
              f"sessions={h['trader']['sessions']}")

        bal = (await c.get(f"{API}/api/trader/balance")).json()
        check("D1 balance 信封搬运正确",
              bal["ok"] and bal["status"] == "succeed"
              and bal["data"].get("可用金额") == "987654.32",
              f"code={bal.get('code')} data={bal.get('data')}")

        pos = (await c.get(f"{API}/api/trader/position")).json()
        check("D2 position 信封搬运正确",
              pos["ok"] and len(pos["data"].get("positions", [])) == 1)

        # --- B. 风控：dry_run 拦截且不得触达受控端 ---------------------------
        # W2-5 之后下单必须有 advice_id：先落建议、设 PIN、确认，再下单
        await c.post(f"{API}/api/confirm/pin", json={"pin": "246810"})
        nonce = (await c.post(f"{API}/api/confirm/nonce")).json()["nonce"]
        adv = (await c.post(f"{API}/api/advice", json={
            "symbol": "600000", "market": "USHA", "side": "buy", "qty": 100,
            "price_ref": 8.5, "stop_loss": 8.1, "thesis": "e2e 自检建议",
            "confidence": "medium", "evidence": {"backtest": 12.0},
        })).json()
        await c.post(f"{API}/api/advice/{adv['id']}/decide",
                     json={"decision": "accept", "nonce": nonce, "pin": "246810"})

        before = len(received)
        order = (await c.post(f"{API}/api/order", json={
            "side": "buy", "stock_no": "600000", "amount": 100, "price": 8.5,
            "advice_id": adv["id"]})).json()
        if health["risk"]["dry_run"]:
            check("B1 dry_run 拦截下单", order["ok"] is False
                  and order["code"] == "risk_dry_run", f"code={order.get('code')}")
            check("B2 dry_run 未向受控端发任何下单帧", len(received) == before,
                  f"收到 {len(received) - before} 个多余帧")
        else:
            check("B1 dry_run 关闭时下单已下发", len(received) == before + 1)
            call = received[-1]
            check("B3 下发的 client_order_id 合规",
                  bool(COID_RE.match(str(call["params"].get("client_order_id")))),
                  str(call["params"].get("client_order_id")))

        # --- 只读白名单：禁止透传下单方法 -----------------------------------
        r = await c.post(f"{API}/api/trader/call", json={"method": "buy", "params": {}})
        check("E1 /api/trader/call 拒绝写方法", r.status_code == 403,
              f"HTTP {r.status_code}")

        # --- G. 建议台账链路 --------------------------------------------------
        adv = (await c.post(f"{API}/api/advice", json={
            "symbol": "600000", "market": "USHA", "side": "buy", "qty": 100,
            "price_ref": 8.5, "stop_loss": 8.0, "thesis": "e2e 测试建议",
            "confidence": "medium", "evidence": {"test": True}, "source": "cli"})).json()
        check("G1 创建建议成功", adv.get("id", "").startswith("adv-"),
              f"id={adv.get('id')}")
        advice_id = adv.get("id", "")

        listed = (await c.get(f"{API}/api/advice", params={"status": "proposed"})).json()
        check("G2 建议列表可查", listed.get("count", 0) >= 1,
              f"count={listed.get('count')}")

        decided = (await c.post(f"{API}/api/advice/{advice_id}/decide",
                                json={"decision": "reject"})).json()
        check("G3 拒绝建议后状态为 rejected", decided.get("status") == "rejected",
              f"status={decided.get('status')}")

        stats = (await c.get(f"{API}/api/advice/stats", params={"period": "week"})).json()
        check("G4 建议统计可查", "total" in stats and stats["total"] >= 1,
              f"total={stats.get('total')}")

        # --- H. 监控规则链路 --------------------------------------------------
        rule = (await c.post(f"{API}/api/alerts/rules", json={
            "id": "e2e-rule-1", "type": "system_degraded",
            "cooldown_secs": 0, "daily_limit": 5, "level": "P0",
            "channels": ["desk"], "enabled": True})).json()
        check("H1 添加监控规则成功", rule.get("id") == "e2e-rule-1",
              f"id={rule.get('id')}")

        rules = (await c.get(f"{API}/api/alerts/rules")).json()
        check("H2 规则列表可查", rules.get("count", 0) >= 1,
              f"count={rules.get('count')}")

        # --- I. 记忆链路 ------------------------------------------------------
        mem = (await c.post(f"{API}/api/memory", json={
            "category": "preference", "key": "risk_tolerance",
            "value": "保守", "source": "e2e-check", "source_type": "manual"})).json()
        check("I1 创建记忆成功", mem.get("id", "").startswith("mem-"),
              f"id={mem.get('id')}")
        mem_id = mem.get("id", "")

        mems = (await c.get(f"{API}/api/memory", params={"category": "preference"})).json()
        check("I2 记忆列表可查", mems.get("count", 0) >= 1,
              f"count={mems.get('count')}")

        deleted = (await c.delete(f"{API}/api/memory/{mem_id}")).json()
        check("I3 删除记忆成功", deleted.get("deleted") == mem_id,
              f"deleted={deleted.get('deleted')}")

        # --- J. 信任状态 ------------------------------------------------------
        trust = (await c.get(f"{API}/api/trust")).json()
        check("J1 信任状态可查", "current_level" in trust,
              f"level={trust.get('current_level')}")

        # --- 离线兜底 --------------------------------------------------------
        task.cancel()
        await asyncio.sleep(0.5)
        offline = (await c.get(f"{API}/api/trader/balance"))
        check("F1 受控端离线时返回 503 而非 500", offline.status_code == 503,
              f"HTTP {offline.status_code}")

    print(f"\n{sum(_results)}/{len(_results)} 通过")
    return 0 if all(_results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
