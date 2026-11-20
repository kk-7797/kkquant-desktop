"""把 QuantDesk 的 AI 交易员装进 Octop（幂等，可重复执行）。

部署内容
--------
1. **Agent 包文件** → ``~/.octop/agents/quant-desk/.octop/``
   - ``SOUL.md``        主 Agent 人设（交易纪律、六条铁律、输出规范）
   - ``manifest.json``  Agent 定义（名称、欢迎语、快捷指令、定时任务示例）
   - ``agents/*.md``    三个子智能体：market-analyst / risk-officer / execution-trader
   - ``skills/quant-desk/SKILL.md``  工具用法 + 三条高危语义
2. **Agent 注册** → ``~/.octop/octop.db`` 的 ``agents`` 表（默认开启）
3. **定时任务** → ``cron_jobs`` 表（需 ``--with-cron``，见下方说明）

用法::

    python scripts/install_octop.py                 # 部署 Agent 包 + 注册
    python scripts/install_octop.py --with-cron     # 额外写入盘前/盘后等定时任务
    python scripts/install_octop.py --uninstall     # 移除
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import time
import urllib.request
from pathlib import Path

AGENT_ID = "quant-desk"
OCTOP_PORT = 8088

HERE = Path(__file__).resolve().parent
PKG = HERE.parent / "octop"          # 工程内的 octop/ 目录（可版本化）

# 与 manifest.json 的 task_examples 对应；schedule_spec 用 Octop 的自然语言格式
CRON_JOBS = [
    ("盘前简报", "每个交易日 08:45",
     "生成盘前简报：先查系统状态与风控模式，再看我的持仓和可用资金，然后对持仓逐个做"
     "技术面点评，最后给出今天需要关注的风险点和操作建议。"),
    ("盘中异动监控", "每个交易日 09:35、11:25、14:50",
     "检查我的持仓异动：逐只查现价，跌幅超 3% 或跌破止损位的立即提醒我，"
     "并说明是否建议减仓。"),
    ("盘后复盘", "每个交易日 15:10",
     "做一次盘后复盘：查今日已成交委托和当前持仓，对比成本价算浮动盈亏，"
     "点评今天做对和做错的地方，并把结论记进长期记忆。"),
    ("周度统计", "每周五 16:00",
     "对本周所有成交做一次复盘：统计胜率、盈亏比、最大单笔亏损，"
     "并指出需要改进的操作模式。"),
]


def octop_home() -> Path:
    return Path.home() / ".octop"


def agent_dir() -> Path:
    return octop_home() / "agents" / AGENT_ID


def is_running() -> bool:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{OCTOP_PORT}", timeout=1.5)
        return True
    except Exception:
        return False


def deploy_files(remove: bool) -> int:
    """复制（或删除）Agent 包文件。返回改动的文件数。"""
    target = agent_dir() / ".octop"
    if remove:
        if agent_dir().exists():
            shutil.rmtree(agent_dir())
            print(f"  已删除 {agent_dir()}")
            return 1
        return 0

    if not PKG.exists():
        print(f"  找不到 Agent 包源目录：{PKG}")
        return 0

    changed = 0
    target.mkdir(parents=True, exist_ok=True)

    # SOUL.md / manifest.json → .octop/
    for name in ("SOUL.md", "manifest.json"):
        src = PKG / name
        if not src.exists():
            print(f"  跳过（源缺失）：{name}")
            continue
        dst = target / name
        if not dst.exists() or dst.read_bytes() != src.read_bytes():
            shutil.copy2(src, dst)
            changed += 1
            print(f"  {name}")

    # agents/*.md → .octop/agents/
    src_agents = PKG / "agents"
    if src_agents.is_dir():
        dst_agents = target / "agents"
        dst_agents.mkdir(parents=True, exist_ok=True)
        for md in src_agents.glob("*.md"):
            dst = dst_agents / md.name
            if not dst.exists() or dst.read_bytes() != md.read_bytes():
                shutil.copy2(md, dst)
                changed += 1
                print(f"  agents/{md.name}")

    # skills/quant-desk/SKILL.md → .octop/skills/quant-desk/
    src_skills = PKG / "skills"
    if src_skills.is_dir():
        for skill_dir in src_skills.iterdir():
            if not skill_dir.is_dir():
                continue
            dst_dir = target / "skills" / skill_dir.name
            dst_dir.mkdir(parents=True, exist_ok=True)
            for f in skill_dir.rglob("*"):
                if f.is_file():
                    dst = dst_dir / f.relative_to(skill_dir)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if not dst.exists() or dst.read_bytes() != f.read_bytes():
                        shutil.copy2(f, dst)
                        changed += 1
                        print(f"  skills/{skill_dir.name}/{f.relative_to(skill_dir)}")
    return changed


def _manifest_meta() -> tuple[str, str, str, str]:
    """从 manifest.json 取 name / description / welcome / color / icon。"""
    mf = json.loads((PKG / "manifest.json").read_text(encoding="utf-8"))
    label = mf.get("label", {}).get("zh", AGENT_ID)
    desc = mf.get("description", {}).get("zh", "")
    welcome = mf.get("welcome_message", {}).get("zh", "")
    return label, desc, welcome, mf.get("color", "#0f766e")


def register_db(remove: bool, with_cron: bool) -> int:
    db = octop_home() / "octop.db"
    if not db.exists():
        print(f"  跳过注册：{db} 不存在")
        return 0

    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    changed = 0
    try:
        # 取主 agent 的 user_id 与 config 作为模板（新 agent 要能正常起会话）
        main = conn.execute("select * from agents where agent_id='main' limit 1").fetchone()
        user_id = main["user_id"] if main else "1"
        config_json = main["config_json"] if main else "{}"
        if config_json and AGENT_ID not in config_json:
            try:
                cfg = json.loads(config_json)
                cfg["workspace_dir"] = cfg.get("workspace_dir", "")
                config_json = json.dumps(cfg, ensure_ascii=False)
            except Exception:
                pass

        if remove:
            for sql, args in (
                ("delete from agents where agent_id=?", (AGENT_ID,)),
                ("delete from cron_jobs where agent_id=?", (AGENT_ID,)),
            ):
                cur = conn.execute(sql, args)
                if cur.rowcount:
                    changed += cur.rowcount
            conn.commit()
            return changed

        label, desc, welcome, color = _manifest_meta()
        exists = conn.execute(
            "select 1 from agents where agent_id=?", (AGENT_ID,)).fetchone()
        if exists:
            conn.execute(
                "update agents set name=?, description=?, welcome_message=?, color=?, "
                "icon_name=?, enabled=1, updated_at=? where agent_id=?",
                (label, desc, welcome, color, "trending-up", str(int(time.time())), AGENT_ID))
            print(f"  更新 Agent 注册：{label}")
        else:
            conn.execute(
                "insert into agents (agent_id, user_id, name, description, welcome_message, "
                "system_prompt, enabled, config_json, icon_name, color, kind, "
                "template_name, created_at, updated_at) "
                "values (?,?,?,?,?,?,1,?,?,?,?,?,?,?)",
                (AGENT_ID, user_id, label, desc, welcome, None, config_json,
                 "trending-up", color, "expert", AGENT_ID,
                 str(int(time.time())), str(int(time.time()))))
            print(f"  注册 Agent：{label}")
        changed += 1

        if with_cron:
            now = str(int(time.time()))
            for name, spec, prompt in CRON_JOBS:
                row = conn.execute(
                    "select 1 from cron_jobs where agent_id=? and name=?",
                    (AGENT_ID, name)).fetchone()
                if row:
                    continue
                conn.execute(
                    "insert into cron_jobs (cron_id, agent_id, user_id, schedule_spec, "
                    "prompt, name, enabled, fresh_thread, task_type, created_at, updated_at) "
                    "values (?,?,?,?,?,?,1,1,?,?,?)",
                    (f"{AGENT_ID}-{abs(hash(name)) % 10**8}", AGENT_ID, user_id,
                     spec, prompt, name, "scheduled", now, now))
                print(f"  定时任务：{name}（{spec}）")
                changed += 1
        conn.commit()
    except sqlite3.Error as exc:
        print(f"  数据库操作失败（已回滚）：{exc}")
        conn.rollback()
    finally:
        conn.close()
    return changed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--with-cron", action="store_true",
                    help="额外写入盘前/盘中/盘后/周度四个定时任务")
    ap.add_argument("--no-db", action="store_true", help="只部署文件，不动数据库")
    args = ap.parse_args()

    print("QuantDesk → Octop" + ("（卸载）" if args.uninstall else ""))

    if is_running():
        print(f"  注意：Octop 正在运行（:{OCTOP_PORT}），改动需重启 Octop 后生效。")

    n_files = deploy_files(args.uninstall)
    n_db = 0 if args.no_db else register_db(args.uninstall, args.with_cron)

    if args.uninstall:
        print(f"\n完成：移除 {n_files} 个文件、{n_db} 条记录。")
        return 0

    print(f"\n完成：{n_files} 个文件、{n_db} 条记录。")
    print(f"Agent 目录：{agent_dir()}")
    if not args.with_cron:
        print("\n定时任务未写入数据库（避免误触发）。Agent 页的「定时任务示例」里"
              "已内置盘前简报/盘中监控/盘后复盘/周度统计四条，可在 Octop 里一键启用；"
              "或用 --with-cron 直接写入。")
    print("\n下一步：")
    print("  1. 启动后端：python -m uvicorn quant_desk.api.app:app --port 18788")
    print("  2. 重启 Octop，选择 Agent「QuantDesk · 量化交易员」")
    print("  3. 试试：「给我一份盘前简报」")
    return 0


if __name__ == "__main__":
    sys.exit(main())
