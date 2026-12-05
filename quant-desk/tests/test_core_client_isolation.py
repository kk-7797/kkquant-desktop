"""B3：http 模式下客户端不得 import 私有模块。

打包拆分的前提是「客户端产物只含 public」。这里用导入钩子模拟私有模块缺失，
在子进程里 import api 并 create_app；一旦有人把私有 import 放回模块级，测试立即失败。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
BOUNDARY = ROOT / "boundary.toml"

_SCRIPT = """
import json
import os
import sys

sys.path.insert(0, os.environ["KK_SRC"])
os.environ["QD_CORE_MODE"] = "http"
os.environ["QD_CORE_AUTOSTART"] = "0"

BLOCKED = set(json.loads(os.environ["KK_PRIVATE_MODULES"]))


class Blocker:
    def find_spec(self, fullname, path=None, target=None):
        parts = fullname.split(".")
        if len(parts) >= 2 and parts[0] == "quant_desk" and parts[1] in BLOCKED:
            raise ImportError("private module blocked: " + fullname)
        return None


sys.meta_path.insert(0, Blocker())

import quant_desk.api.app as api_app

api_app.create_app()
print("ok")
"""


def _private_modules() -> list[str]:
    text = BOUNDARY.read_text(encoding="utf-8")
    block = re.search(r"private\s*=\s*\[(.*?)\]", text, re.S)
    assert block is not None, "boundary.toml 缺少 private 列表"
    return re.findall(r'"([^"]+)"', block.group(1))


def test_client_imports_without_private_modules(tmp_path: Path) -> None:
    private = _private_modules()
    assert "strategy" in private and "kkcore" in private

    env = dict(os.environ)
    env.pop("QD_CORE_MODE", None)
    env["KK_SRC"] = str(SRC)
    env["KK_PRIVATE_MODULES"] = json.dumps(private)
    env["QD_HOME"] = str(tmp_path)
    env["QD_DATA_DIR"] = str(tmp_path)

    proc = subprocess.run(
        [sys.executable, "-c", _SCRIPT],
        capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=120,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert "ok" in proc.stdout
