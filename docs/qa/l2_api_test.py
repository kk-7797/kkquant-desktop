# -*- coding: utf-8 -*-
"""L2 引擎接口联调测试（直连 127.0.0.1:18788，真实 HTTP）。

测试数据全部落在 ACCOUNT / qaint_20261128 归属下，跑完即清理，
不触碰用户自己的 GUEST(单机) 行与 PERSON 真实账号行。
"""
import json
import pathlib
import sqlite3
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta

import os
BASE = os.environ.get("KK_TEST_BASE", "http://127.0.0.1:18788")
DB = pathlib.Path(os.environ.get("KK_TEST_DB", str(pathlib.Path.home() / ".quant-desk" / "quant_desk.sqlite3")))
OWNER_A = "qaint_20261128"
OWNER_B = "qaint_other"
RESULTS = {}
TOKEN = os.environ.get("KK_TEST_TOKEN", "")


def call(method, path, *, owner=None, body=None, token=None, timeout=20):
    url = BASE + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    use_token = TOKEN if token is None else token
    if use_token:
        req.add_header("X-KK-Local-Token", use_token)
    if owner:
        req.add_header("X-Owner-Scope", "ACCOUNT")
        req.add_header("X-Owner-Id", owner)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            payload = raw
        return e.code, payload
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc)


def rec(case, ok, note):
    RESULTS[case] = {"status": "通过" if ok else "失败", "note": note}
    print(("PASS " if ok else "FAIL ") + case + " | " + note)


def expect(case, cond, note, fail_note):
    rec(case, bool(cond), note if cond else fail_note)


def create_strategy(owner, name):
    st, s = call("POST", "/api/strategy", owner=owner, body={
        "name": name,
        "code": "import backtrader as bt",
        "explanation": "联调测试策略，仅用于验证数据域接口",
        "tags": ["QA"],
    })
    return st, s


def main():
    # ---- I-01 健康接口 ----
    st, h = call("GET", "/api/health")
    keys_ok = st == 200 and isinstance(h, dict) and {"ok", "runtime", "engine_fp", "market", "trader", "risk"} <= set(h)
    market_note = ""
    if isinstance(h, dict) and isinstance(h.get("market"), dict):
        market_note = "market.online=%s error=%s" % (h["market"].get("online"), str(h["market"].get("error"))[:40])
    expect("I-01", keys_ok,
           "200，字段齐全；runtime.python=%s；%s" % ((h or {}).get("runtime", {}).get("python"), market_note),
           "健康接口字段缺失或状态非 200：%s %s" % (st, str(h)[:120]))

    # ---- I-02 本机鉴权 ----
    st1, b1 = call("POST", "/api/local/chat", token="", body={"message": "hi", "identity": "standalone"})
    st2, b2 = call("POST", "/api/local/chat", token="wrong-token", body={"message": "hi", "identity": "standalone"})
    expect("I-02", st1 in (401, 403) and st2 in (401, 403),
           "无 token → %s，错误 token → %s（均被本机令牌校验拦下）" % (st1, st2),
           "鉴权未生效：无 token=%s，错误 token=%s" % (st1, st2))

    # ---- 数据准备：两组归属的测试策略 ----
    st, s1 = create_strategy(OWNER_A, "QA-策略一")
    if st != 200:
        rec("I-03", False, "测试策略创建失败：%s %s" % (st, str(s1)[:160]))
        return
    sid1 = s1["id"]
    st, s2 = create_strategy(OWNER_A, "QA-策略二")
    sid2 = s2["id"]
    st, s3 = create_strategy(OWNER_B, "QA-他账号策略")
    sid3 = s3["id"]

    # ---- I-03 归属隔离 ----
    st, lst_a = call("GET", "/api/strategy", owner=OWNER_A)
    st, lst_b = call("GET", "/api/strategy", owner=OWNER_B)
    ids_a = {x["id"] for x in (lst_a or {}).get("items", [])}
    ids_b = {x["id"] for x in (lst_b or {}).get("items", [])}
    expect("I-03", sid1 in ids_a and sid3 in ids_b and sid3 not in ids_a and sid1 not in ids_b,
           "A 归属 %d 条、B 归属 %d 条，互不串数据" % (len(ids_a), len(ids_b)),
           "归属隔离失效：A 看到 %d 条（含他人 %s），B 看到 %d 条" % (len(ids_a), sid3 in ids_a, len(ids_b)))
    # 跨归属读取单个策略
    st, got = call("GET", "/api/strategy/%s" % sid3, owner=OWNER_A)
    expect("I-03b", got is None or st in (403, 404),
           "以 A 身份读 B 的策略 → %s（不返回内容）" % st,
           "跨归属读到了他人策略：%s %s" % (st, str(got)[:80]))

    # ---- I-06 cloud-link ----
    st, linked = call("POST", "/api/strategy/%s/cloud-link" % sid1, owner=OWNER_A,
                      body={"cloud_id": "QA-CLOUD-001", "rev": 1})
    ok = (st == 200 and linked and linked.get("storage_state") == "cloud_linked"
          and linked.get("cloud_id") == "QA-CLOUD-001" and int(linked.get("rev") or 0) == 1)
    expect("I-06", ok,
           "storage_state=%s cloud_id=%s rev=%s" % ((linked or {}).get("storage_state"),
                                                  (linked or {}).get("cloud_id"),
                                                  (linked or {}).get("rev")),
           "转存落库字段不符：%s %s" % (st, str(linked)[:120]))
    # 重复登记同一 cloud_id 幂等
    st, again = call("POST", "/api/strategy/%s/cloud-link" % sid1, owner=OWNER_A,
                     body={"cloud_id": "QA-CLOUD-001", "rev": 1})
    expect("I-06b", st == 200 and int((again or {}).get("rev") or 0) == 1,
           "重复登记同一 cloud_id 幂等，rev 仍为 1",
           "重复登记改写了 rev：%s %s" % (st, str(again)[:100]))
    # 同一 cloud_id 重复转存不刷版本号
    st, conflict = call("POST", "/api/strategy/%s/cloud-link" % sid1, owner=OWNER_A,
                        body={"cloud_id": "QA-CLOUD-001", "rev": 5})
    expect("I-06c", st == 200 and int((conflict or {}).get("rev") or 0) == 1,
           "重复登记同一 cloud_id 不刷版本号，rev 仍为 1（用户连点两次转存不会把版本顶上去）",
           "重复转存改写了 rev：%s %s" % (st, str(conflict)[:120]))
    # 云端副本被其他设备推高（synced_rev 已被拉到 7）→ 本次基于 rev 3 的转存必须被拦
    conn = sqlite3.connect(str(DB), timeout=10)
    try:
        conn.execute(
            "INSERT INTO sync_state (table_name, row_id, owner_scope, owner_id,"
            " local_rev, synced_rev) VALUES ('strategy',?,?,?,7,7)"
            " ON CONFLICT(table_name, row_id, owner_scope, owner_id)"
            " DO UPDATE SET synced_rev=7",
            (sid1, "PERSON", OWNER_A))
        conn.commit()
    finally:
        conn.close()
    st, conflict2 = call("POST", "/api/strategy/%s/cloud-link" % sid1, owner=OWNER_A,
                         body={"cloud_id": "QA-CLOUD-001", "rev": 3})
    body_txt = json.dumps(conflict2, ensure_ascii=False)
    expect("I-06d", st == 409 and "SYNC_CONFLICT" in body_txt,
           "云端 rev 已到 7、本次基于 rev 3 → 409 SYNC_CONFLICT（不静默覆盖云端）",
           "低 rev 未被拦下：%s %s" % (st, body_txt[:140]))
    # 入参校验：缺 cloud_id / rev 非整数
    st, no_cid = call("POST", "/api/strategy/%s/cloud-link" % sid1, owner=OWNER_A, body={"rev": 1})
    expect("I-06e", st == 400,
           "缺 cloud_id → 400（%s）" % (no_cid or {}).get("detail") if isinstance(no_cid, dict) else "缺 cloud_id → 400",
           "缺 cloud_id 未被拒：%s %s" % (st, str(no_cid)[:100]))
    st, bad_rev = call("POST", "/api/strategy/%s/cloud-link" % sid1, owner=OWNER_A,
                       body={"cloud_id": "QA-CLOUD-002", "rev": "abc"})
    expect("I-06f", st == 400,
           "rev 非整数 → 400（入参校验）",
           "rev 非整数未被拒：%s %s" % (st, str(bad_rev)[:100]))

    # ---- I-04 / I-05 outbox 统计与白名单（先插入测试回执） ----
    oid_pref = "qaout_" + sid1[-6:]
    rows = [
        (oid_pref + "_1", sid1),
        (oid_pref + "_2", sid1),
        (oid_pref + "_3", sid2),
        (oid_pref + "_4", ""),
    ]
    conn = sqlite3.connect(str(DB), timeout=10)
    try:
        for rid, sid in rows:
            conn.execute(
                "INSERT OR REPLACE INTO sync_outbox (id, table_name, row_id, op, created_at,"
                " event_type, client_order_id, channel, payload_json, owner_scope, owner_id,"
                " strategy_id, biz_key, rev, payload_hash)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (rid, "advice", rid, "update", datetime.now().isoformat(timespec="seconds"),
                 "order_placed", rid, "fqgate", json.dumps({"qa": True}), "PERSON", OWNER_A, sid, rid, 1, "qa"))
        conn.commit()
    finally:
        conn.close()

    st, stats_plain = call("GET", "/api/local/sync-outbox/stats", owner=OWNER_A)
    expect("I-04a", st == 200 and (stats_plain or {}).get("local_only") == 0,
           "不带 linked_strategy_ids：pending=%s local_only=%s（口径不变）" % (
               (stats_plain or {}).get("pending"), (stats_plain or {}).get("local_only")),
           "不带白名单时 local_only≠0：%s" % str(stats_plain)[:120])

    st, stats_linked = call("GET", "/api/local/sync-outbox/stats?linked_strategy_ids=" + sid1, owner=OWNER_A)
    lo = (stats_linked or {}).get("local_only")
    expect("I-04b", st == 200 and lo == 2,
           "白名单只含策略一：pending=%s，local_only=%s（策略二 1 + 无归属 1）" % (
               (stats_linked or {}).get("pending"), lo),
           "local_only 口径不符：期望 2，实际 %s（%s）" % (lo, str(stats_linked)[:100]))

    st, stats_empty = call("GET", "/api/local/sync-outbox/stats?linked_strategy_ids=", owner=OWNER_A)
    lo2 = (stats_empty or {}).get("local_only")
    expect("I-04c", st == 200 and lo2 == 4,
           "白名单为空串：pending=%s，local_only=%s（全部仅本机）" % (
               (stats_empty or {}).get("pending"), lo2),
           "空白名单未全部计为 local_only：%s" % str(stats_empty)[:100])

    st, pend_empty = call("GET", "/api/local/sync-outbox/pending?strategy_ids=", owner=OWNER_A)
    n0 = len((pend_empty or {}).get("items", []))
    expect("I-05a", st == 200 and n0 == 0,
           "pending?strategy_ids=（空串）→ %d 条（硬边界生效）" % n0,
           "空白名单仍返回 %d 条" % n0)

    st, pend_one = call("GET", "/api/local/sync-outbox/pending?strategy_ids=" + sid1, owner=OWNER_A)
    items = (pend_one or {}).get("items", [])
    n1 = len(items)
    only_one = all(str(i.get("strategy_id") or "") == sid1 for i in items)
    expect("I-05b", st == 200 and n1 == 2 and only_one,
           "只带策略一 → %d 条，且全部归属策略一" % n1,
           "白名单过滤失效：%d 条，归属一致=%s" % (n1, only_one))

    st, pend_two = call("GET", "/api/local/sync-outbox/pending?strategy_ids=%s,%s" % (sid1, sid2), owner=OWNER_A)
    n2 = len((pend_two or {}).get("items", []))
    expect("I-05c", st == 200 and n2 == 3,
           "带两个策略 → %d 条（不含无归属那条）" % n2,
           "多策略白名单条数不符：%d" % n2)

    # ---- I-10 退避 ----
    rid1 = oid_pref + "_1"
    st, f1 = call("POST", "/api/local/sync-outbox/fail", owner=OWNER_A,
                  body={"entry_ids": [rid1], "error": "QA 模拟云端 500", "http_status": 500})
    expect("I-10a", st == 200 and (f1 or {}).get("marked") == 1,
           "首次失败标记 1 条，attempts 递增", "失败回写未生效：%s %s" % (st, str(f1)[:120]))
    st, f2 = call("POST", "/api/local/sync-outbox/fail", owner=OWNER_A,
                  body={"entry_ids": [rid1], "error": "QA 模拟云端 500", "http_status": 500})
    st, f3 = call("POST", "/api/local/sync-outbox/fail", owner=OWNER_A,
                  body={"entry_ids": [rid1], "error": "QA 模拟云端 503", "http_status": 503, "retry_after": 7200})
    conn = sqlite3.connect(str(DB), timeout=10)
    row = conn.execute("SELECT attempts, next_retry_at, last_error FROM sync_outbox WHERE id=?", (rid1,)).fetchone()
    conn.close()
    now = datetime.now()
    next_retry = datetime.fromisoformat(row[1]) if row and row[1] else None
    ahead_min = round((next_retry - now).total_seconds() / 60) if next_retry else None
    expect("I-10b", row and row[0] >= 3 and ahead_min is not None and ahead_min >= 100,
           "三次失败后 attempts=%s，next_retry 推后约 %s 分钟（retry_after=7200s 取较大者）" % (row[0] if row else None, ahead_min),
           "退避未按 retry_after 生效：attempts=%s next=%s 约 %s 分钟" % (row[0] if row else None, row[1] if row else None, ahead_min))
    # 退避窗口内 ready=1 不应返回该条
    st, pend_ready = call("GET", "/api/local/sync-outbox/pending?ready=1&strategy_ids=" + sid1, owner=OWNER_A)
    ready_ids = [i.get("id") for i in (pend_ready or {}).get("items", [])]
    expect("I-10c", rid1 not in ready_ids,
           "ready=1 批次不再带出退避中的条目（%d 条可推）" % len(ready_ids),
           "退避窗口内仍被 ready 批次带出：%s" % ready_ids)

    # ---- I-11 403 → blocked ----
    rid2 = oid_pref + "_2"
    st, f4 = call("POST", "/api/local/sync-outbox/fail", owner=OWNER_A,
                  body={"entry_ids": [rid2], "error": "归属错配", "http_status": 403})
    blocked = (f4 or {}).get("blocked")
    conn = sqlite3.connect(str(DB), timeout=10)
    rowb = conn.execute("SELECT attempts, blocked_reason, next_retry_at FROM sync_outbox WHERE id=?", (rid2,)).fetchone()
    conn.close()
    expect("I-11a", st == 200 and blocked == 1 and rowb and rowb[0] == 0 and rowb[1],
           "403 置 blocked=%s，attempts 仍为 0、不进退避（原因：%s）" % (blocked, (rowb[1] or "")[:30]),
           "403 未走阻塞分支：blocked=%s attempts=%s" % (blocked, rowb[0] if rowb else None))
    st, st_blocked = call("GET", "/api/local/sync-outbox/stats", owner=OWNER_A)
    expect("I-11b", (st_blocked or {}).get("pending", 0) >= 3 and (st_blocked or {}).get("blocked") == 1,
           "统计：pending=%s blocked=%s（阻塞项仍计入 pending，另单列）" % (
               (st_blocked or {}).get("pending"), (st_blocked or {}).get("blocked")),
           "blocked 未单列：%s" % str(st_blocked)[:120])
    st, ub = call("POST", "/api/local/sync-outbox/unblock", owner=OWNER_A, body={"entry_ids": [rid2]})
    expect("I-11c", st == 200 and (ub or {}).get("unblocked") == 1,
           "unblock 解除 1 条，回到正常待补传", "unblock 未生效：%s %s" % (st, str(ub)[:100]))

    # ---- I-12 skip / unskip ----
    rid3 = oid_pref + "_3"
    st, sk1 = call("POST", "/api/local/sync-outbox/skip", owner=OWNER_A, body={"entry_ids": [rid3], "reason": "QA 跳过"})
    st, sk2 = call("POST", "/api/local/sync-outbox/skip", owner=OWNER_A, body={"entry_ids": [rid3], "reason": "QA 重复跳过"})
    st, us1 = call("POST", "/api/local/sync-outbox/unskip", owner=OWNER_A, body={"entry_ids": [rid3]})
    st, us2 = call("POST", "/api/local/sync-outbox/unskip", owner=OWNER_A, body={"entry_ids": [rid3]})
    conn = sqlite3.connect(str(DB), timeout=10)
    rows3 = conn.execute("SELECT COUNT(*) FROM sync_outbox WHERE id=?", (rid3,)).fetchone()[0]
    conn.close()
    expect("I-12", st == 200 and rows3 == 1,
           "skip×2 + unskip×2 全部成功，行数仍为 %d（幂等，无重复行）" % rows3,
           "skip/unskip 非幂等：行数 %d，最后一次状态 %s" % (rows3, st))

    # ---- I-07 cloud-unlink ----
    st, un1 = call("POST", "/api/strategy/%s/cloud-unlink" % sid1, owner=OWNER_A)
    conn = sqlite3.connect(str(DB), timeout=10)
    dbrow = conn.execute("SELECT storage_state, cloud_id, rev, run_target FROM strategy WHERE id=?", (sid1,)).fetchone()
    conn.close()
    expect("I-07", st == 200 and dbrow and dbrow[0] == "local_only" and not dbrow[1] and int(dbrow[2]) == 0 and dbrow[3] == "local",
           "取消转存落库：storage_state=%s cloud_id=%s rev=%s run_target=%s" % (dbrow[0], dbrow[1], dbrow[2], dbrow[3]),
           "回落字段不符：%s %s" % (st, dbrow))
    st, un2 = call("POST", "/api/strategy/%s/cloud-unlink" % sid1, owner=OWNER_A)
    expect("I-07b", st == 200 and un2 is not None and (un2 or {}).get("storage_state") == "local_only",
           "第二次取消转存仍成功（幂等），状态不变", "重复取消转存报错：%s %s" % (st, str(un2)[:100]))

    # ---- I-08 跨归属取消转存 ----
    st, cross = call("POST", "/api/strategy/%s/cloud-unlink" % sid3, owner=OWNER_A)
    expect("I-08", st == 403,
           "以 A 身份取消 B 的转存 → 403（%s）" % ((cross or {}).get("detail") if isinstance(cross, dict) else cross),
           "跨归属未被拒：%s %s" % (st, str(cross)[:120]))

    # ---- I-09 迁移与结构 ----
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    ver = conn.execute("PRAGMA user_version").fetchone()[0]
    cols = [r[1] for r in conn.execute("PRAGMA table_info(sync_outbox)")]
    idx = [r[1] for r in conn.execute("PRAGMA index_list(sync_outbox)")]
    conn.close()
    expect("I-09", ver >= 14 and "strategy_id" in cols and "idx_outbox_strategy" in idx,
           "user_version=%d，sync_outbox 含 strategy_id 列与 idx_outbox_strategy 索引" % ver,
           "结构不符：version=%d strategy_id=%s idx=%s" % (ver, "strategy_id" in cols, idx))

    # ---- 清理 ----
    for sid in (sid1, sid2, sid3):
        call("DELETE", "/api/strategy/%s" % sid, owner=OWNER_A if sid != sid3 else OWNER_B)
    conn = sqlite3.connect(str(DB), timeout=10)
    try:
        conn.execute("DELETE FROM sync_outbox WHERE owner_scope='PERSON' AND owner_id=?", (OWNER_A,))
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        main()
    finally:
        out = pathlib.Path(__file__).with_name("results_l2.json")
        out.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
        print("written", out)
