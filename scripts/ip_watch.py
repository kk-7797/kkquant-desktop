#!/usr/bin/env python3
"""开源代码外流监控：用指纹串去公开渠道找"同源但抹了署名"的副本。

设计要点
--------
* 只依赖标准库（urllib），不往 quant-desk 的依赖里塞东西；
* 每条指纹都算一次查询，渠道之间串行、请求之间 sleep，避免把 GitHub / 搜索引擎
  限流打成 403；
* 命中结果按 ``关键词 + 链接`` 去重，历史记在 ``docs/ip-watch/seen.json``，
  每天只看"新出现"的，不在报告里重复刷同一条；
* 任何渠道失败都不影响其它渠道，也不让脚本非零退出——这是个巡检脚本，
  网络抖动不该把定时任务标红。

用法
----
    python scripts/ip_watch.py                 # 全量巡检，写当天报告
    python scripts/ip_watch.py --dry-run       # 只打印要搜什么，不发请求
    python scripts/ip_watch.py --only sentinel # 只查哨兵串
    set GITHUB_TOKEN=...                        # 有 token 才能查 GitHub 代码搜索
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WATCH_FILE = ROOT / "scripts" / "ip_watch.json"
OUT_DIR = ROOT / "docs" / "ip-watch"
SEEN_FILE = OUT_DIR / "seen.json"

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) KK-IP-Watch/1.0"


def _get(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"})
    token = os.environ.get("GITHUB_TOKEN")
    if token and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "ignore")


def search_duckduckgo(query: str) -> list[dict]:
    """HTML 端点，不需要 key；结果少但够用。"""
    url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(query)
    raw = _get(url)
    hits = []
    for m in re.finditer(r'<a rel="nofollow" class="result__a" href="([^"]+)"[^>]*>(.*?)</a>', raw, re.S):
        href, title = m.group(1), re.sub(r"<[^>]+>", "", m.group(2))
        decoded = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [href])[0]
        hits.append({"url": decoded, "title": html.unescape(title)[:120]})
    return hits[:10]


def search_bing(query: str) -> list[dict]:
    url = "https://www.bing.com/search?q=" + urllib.parse.quote(query)
    raw = _get(url)
    hits = []
    for m in re.finditer(r'<h2><a href="([^"]+)"[^>]*>(.*?)</a></h2>', raw, re.S):
        title = re.sub(r"<[^>]+>", "", m.group(2))
        hits.append({"url": m.group(1), "title": html.unescape(title)[:120]})
    return hits[:10]


def search_github_code(query: str) -> list[dict]:
    """代码搜索必须带 token，没配就跳过（匿名会被直接 401）。"""
    if not os.environ.get("GITHUB_TOKEN"):
        return []
    url = "https://api.github.com/search/code?q=" + urllib.parse.quote(f'"{query}" in:file') + "&per_page=10"
    data = json.loads(_get(url))
    return [{"url": item["html_url"], "title": item["repository"]["full_name"]} for item in data.get("items", [])]


def search_github_repos(query: str) -> list[dict]:
    """仓库搜索匿名可用（限流 10 次/分钟），对"整体搬运后改名"的项目有效。"""
    url = "https://api.github.com/search/repositories?q=" + urllib.parse.quote(query) + "&per_page=5"
    data = json.loads(_get(url))
    return [{"url": item["html_url"], "title": item["full_name"]} for item in data.get("items", [])]


CHANNELS = [
    ("github-code", search_github_code),
    ("github-repo", search_github_repos),
    ("duckduckgo", search_duckduckgo),
    ("bing", search_bing),
]


def load_seen() -> set[str]:
    if SEEN_FILE.exists():
        try:
            return set(json.loads(SEEN_FILE.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001 - 坏文件按空处理，不能因此中断巡检
            return set()
    return set()


def key_of(fp_id: str, url: str) -> str:
    return hashlib.sha1(f"{fp_id}|{url}".encode()).hexdigest()[:16]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", default="", help="只查某一类：sentinel / copy / identifier")
    args = ap.parse_args()

    spec = json.loads(WATCH_FILE.read_text(encoding="utf-8"))
    items = [f for f in spec["fingerprints"] if not args.only or f["kind"] == args.only]
    if not items:
        print("没有匹配的指纹，检查 --only 的值")
        return 0

    if args.dry_run:
        for f in items:
            print(f"[{f['kind']}] {f['id']}: {f['pattern']}")
        print(f"共 {len(items)} 条，dry-run 不发请求")
        return 0

    seen = load_seen()
    new_hits: list[dict] = []
    for f in items:
        for name, fn in CHANNELS:
            try:
                hits = fn(f["pattern"])
            except Exception as exc:  # noqa: BLE001 - 单渠道失败不影响全局
                print(f"  ! {name} 失败（{f['id']}）：{type(exc).__name__}: {exc}", file=sys.stderr)
                continue
            for h in hits:
                k = key_of(f["id"], h["url"])
                if k in seen:
                    continue
                seen.add(k)
                new_hits.append({**h, "fingerprint": f["id"], "pattern": f["pattern"], "channel": name})
            time.sleep(0.8)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    SEEN_FILE.write_text(json.dumps(sorted(seen), ensure_ascii=False, indent=0), encoding="utf-8")

    today = date.today().isoformat()
    report = OUT_DIR / f"{today}.md"
    lines = [f"# 外流巡检 {today}", "", f"- 指纹条数：{len(items)}", f"- 本轮新命中：{len(new_hits)}", ""]
    if new_hits:
        lines += ["| 指纹 | 渠道 | 标题 | 链接 |", "| --- | --- | --- | --- |"]
        for h in new_hits:
            lines.append(f"| {h['fingerprint']} | {h['channel']} | {h['title']} | {h['url']} |")
    else:
        lines.append("无新增命中。")
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"新命中 {len(new_hits)} 条，报告：{report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
