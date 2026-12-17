"""MCP 因子/横截面工具测试：工具存在性、参数→请求体转换、失败显性、只读约束。

不起真实 QuantDesk 服务：monkeypatch ``mcp_server._get`` / ``_post`` 记录调用，
并验证源码 AST 中这些工具只用只读的 GET/POST（无 PUT/DELETE/直连数据库）。
"""
from __future__ import annotations

import ast
import inspect
import json
from pathlib import Path
from typing import Any

import pytest

import quant_desk.mcp_server as mcp

SERVER_SRC = Path(inspect.getsourcefile(mcp))  # type: ignore[arg-type]

FACTOR_TOOLS = [
    "factor_list",
    "factor_ic",
    "factor_layered",
    "factor_oos",
    "factor_report",
    "factor_compare",
    "factor_cross_section_ic",
    "factor_cross_section_report",
]


class _Recorder:
    """替身 _get/_post：记录 (method, path, payload)，返回可识别的假数据。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, Any]] = []

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        self.calls.append(("GET", path, params))
        return {"factors": [{"name": "momentum"}]}

    async def post(self, path: str, payload: dict[str, Any]) -> Any:
        self.calls.append(("POST", path, payload))
        return {"echo": payload}


@pytest.fixture()
def rec(monkeypatch: pytest.MonkeyPatch) -> _Recorder:
    recorder = _Recorder()
    monkeypatch.setattr(mcp, "_get", recorder.get)
    monkeypatch.setattr(mcp, "_post", recorder.post)
    return recorder


# --- 存在性与注册 -----------------------------------------------------------

def _tool_functions() -> dict[str, ast.AsyncFunctionDef | ast.FunctionDef]:
    tree = ast.parse(SERVER_SRC.read_text(encoding="utf-8"), filename=str(SERVER_SRC))
    out: dict[str, ast.AsyncFunctionDef | ast.FunctionDef] = {}
    for node in tree.body:
        if not isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
            continue
        if any(
            isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
            and d.func.attr == "tool"
            for d in node.decorator_list
        ):
            out[node.name] = node
    return out


def test_seven_factor_tools_exist_and_decorated():
    tools = _tool_functions()
    for name in FACTOR_TOOLS:
        assert name in tools, f"缺少 @mcp.tool() {name}"
        fn = getattr(mcp, name)
        assert inspect.iscoroutinefunction(fn)
    assert len(tools) == 68, f"@mcp.tool() 总数应为 68，实际 {len(tools)}"


# --- 参数转换 ---------------------------------------------------------------

async def test_factor_list_calls_get(rec: _Recorder):
    out = await mcp.factor_list()
    assert rec.calls == [("GET", "/api/factor/factors", None)]
    assert json.loads(out) == {"factors": [{"name": "momentum"}]}


async def test_factor_ic_payload(rec: _Recorder):
    out = await mcp.factor_ic(
        code="600000", market="USZA", factor="reversal", count=300,
        interval="day", adjust="", horizon=3, params_json='{"window": 10}')
    assert json.loads(out)["echo"] == rec.calls[0][2]
    method, path, payload = rec.calls[0]
    assert (method, path) == ("POST", "/api/factor/ic")
    assert payload == {
        "market": "USZA", "code": "600000", "factor": "reversal",
        "count": 300, "interval": "day", "adjust": "",
        "horizon": 3, "params": {"window": 10},
    }


async def test_factor_ic_defaults(rec: _Recorder):
    await mcp.factor_ic(code="600000")
    _, _, payload = rec.calls[0]
    assert payload["market"] == "USHA"
    assert payload["factor"] == "momentum"
    assert payload["count"] == 500
    assert payload["interval"] == "day"
    assert payload["adjust"] == "forward"
    assert payload["horizon"] == 5
    assert payload["params"] == {}


async def test_factor_layered_payload(rec: _Recorder):
    await mcp.factor_layered(code="600000", horizon=10, layers=8)
    method, path, payload = rec.calls[0]
    assert (method, path) == ("POST", "/api/factor/layered")
    assert payload["horizon"] == 10
    assert payload["layers"] == 8
    assert payload["code"] == "600000"


async def test_factor_oos_payload(rec: _Recorder):
    await mcp.factor_oos(code="600000", oos_window=60, oos_step=10)
    method, path, payload = rec.calls[0]
    assert (method, path) == ("POST", "/api/factor/oos")
    assert payload["oos_window"] == 60
    assert payload["oos_step"] == 10
    assert payload["params"] == {}


async def test_factor_report_payload(rec: _Recorder):
    await mcp.factor_report(
        code="600000", layers=4, oos_window=50, oos_step=25,
        params_json='{"window": 20}')
    method, path, payload = rec.calls[0]
    assert (method, path) == ("POST", "/api/factor/report")
    assert payload["layers"] == 4
    assert payload["oos_window"] == 50
    assert payload["oos_step"] == 25
    assert payload["params"] == {"window": 20}


async def test_factor_compare_payload(rec: _Recorder):
    out = await mcp.factor_compare(
        code="600000", factors=["momentum", "reversal"], count=300,
        horizon=3, layers=4, oos_window=50, oos_step=10,
        params_json='{"window": 10}')
    method, path, payload = rec.calls[0]
    assert (method, path) == ("POST", "/api/factor/compare")
    assert payload == {
        "market": "USHA", "code": "600000",
        "factors": ["momentum", "reversal"], "count": 300,
        "interval": "day", "adjust": "forward", "horizon": 3,
        "layers": 4, "oos_window": 50, "oos_step": 10,
        "params": {"window": 10},
    }
    assert json.loads(out)["echo"] == payload


async def test_factor_compare_defaults_all_builtin(rec: _Recorder):
    await mcp.factor_compare(code="600000")
    _, _, payload = rec.calls[0]
    assert payload["factors"] == []
    assert payload["market"] == "USHA"
    assert payload["count"] == 500
    assert payload["horizon"] == 5
    assert payload["params"] == {}


async def test_factor_cross_section_ic_payload(rec: _Recorder):
    codes = ["600000", "600001", "600002", "600003", "600004"]
    out = await mcp.factor_cross_section_ic(
        codes=codes, factor="volatility", horizon=3, params_json='{"window": 5}')
    method, path, payload = rec.calls[0]
    assert (method, path) == ("POST", "/api/factor/cross-section/ic")
    assert payload["codes"] == codes
    assert isinstance(payload["codes"], list)
    assert payload["factor"] == "volatility"
    assert payload["horizon"] == 3
    assert payload["params"] == {"window": 5}
    assert json.loads(out)["echo"] == payload


async def test_factor_cross_section_report_payload(rec: _Recorder):
    codes = ["600000", "600001", "600002", "600003", "600004"]
    await mcp.factor_cross_section_report(codes=codes, layers=6)
    method, path, payload = rec.calls[0]
    assert (method, path) == ("POST", "/api/factor/cross-section/report")
    assert payload["codes"] == codes
    assert payload["layers"] == 6


# --- 本地校验（不发请求） ---------------------------------------------------

@pytest.mark.parametrize("name", ["factor_cross_section_ic", "factor_cross_section_report"])
async def test_cross_section_empty_codes_rejected_locally(name: str, rec: _Recorder):
    out = await getattr(mcp, name)(codes=[])
    assert "codes" in out
    assert rec.calls == []


@pytest.mark.parametrize("name, kwargs", [
    ("factor_ic", {"code": "600000"}),
    ("factor_layered", {"code": "600000"}),
    ("factor_oos", {"code": "600000"}),
    ("factor_report", {"code": "600000"}),
    ("factor_compare", {"code": "600000"}),
    ("factor_cross_section_ic", {"codes": ["600000"]}),
    ("factor_cross_section_report", {"codes": ["600000"]}),
])
async def test_invalid_params_json_rejected_locally(
        name: str, kwargs: dict[str, Any], rec: _Recorder):
    out = await getattr(mcp, name)(params_json="{not json", **kwargs)
    assert "不是合法 JSON" in out
    assert rec.calls == []


# --- 失败显性（HTTP 错误 → 文本，不抛异常） ---------------------------------

@pytest.mark.parametrize("name, kwargs, expected_path", [
    ("factor_list", {}, "/api/factor/factors"),
    ("factor_ic", {"code": "600000"}, "/api/factor/ic"),
    ("factor_layered", {"code": "600000"}, "/api/factor/layered"),
    ("factor_oos", {"code": "600000"}, "/api/factor/oos"),
    ("factor_report", {"code": "600000"}, "/api/factor/report"),
    ("factor_compare", {"code": "600000"}, "/api/factor/compare"),
    ("factor_cross_section_ic", {"codes": ["600000", "600001"]},
     "/api/factor/cross-section/ic"),
    ("factor_cross_section_report", {"codes": ["600000", "600001"]},
     "/api/factor/cross-section/report"),
])
async def test_http_error_returns_explicit_failure_text(
        name: str, kwargs: dict[str, Any], expected_path: str,
        monkeypatch: pytest.MonkeyPatch):
    called: list[str] = []

    async def failing_get(path: str, params: dict[str, Any] | None = None) -> Any:
        called.append(path)
        raise RuntimeError("HTTP 503: 行情源不可用")

    async def failing_post(path: str, payload: dict[str, Any]) -> Any:
        called.append(path)
        raise RuntimeError("HTTP 503: 行情源不可用")

    monkeypatch.setattr(mcp, "_get", failing_get)
    monkeypatch.setattr(mcp, "_post", failing_post)

    out = await getattr(mcp, name)(**kwargs)  # 不抛未捕获异常
    assert called == [expected_path]
    assert "失败" in out
    assert "HTTP 503" in out
    assert "行情源不可用" in out
    assert "QuantDesk 服务已启动" in out


# --- 只读约束 ---------------------------------------------------------------

def test_factor_tools_only_use_readonly_http_calls():
    tools = _tool_functions()
    allowed_names = {"_get", "_post", "get", "post"}
    for name in FACTOR_TOOLS:
        node = tools[name]
        calls: list[tuple[str, str | None]] = []
        for sub in ast.walk(node):
            if not isinstance(sub, ast.Call):
                continue
            func = sub.func
            cname = func.attr if isinstance(func, ast.Attribute) else (
                func.id if isinstance(func, ast.Name) else "")
            if cname in ("_get", "_post", "_delete", "put", "delete", "get", "post",
                         "patch", "request"):
                path = None
                if sub.args:
                    try:
                        path = ast.literal_eval(sub.args[0])
                    except (ValueError, TypeError):
                        path = ast.unparse(sub.args[0])
                calls.append((cname, path))
        assert calls, f"{name} 未走本机 API"
        for cname, path in calls:
            assert cname in allowed_names, f"{name} 出现非只读调用 {cname}"
            assert path is not None and path.startswith("/api/factor/"), (name, path)
        # 函数体内不得出现写 HTTP 方法 / 直连数据库等旁路关键字
        src = ast.get_source_segment(SERVER_SRC.read_text(encoding="utf-8"), node) or ""
        for forbidden in ("_delete", "httpx.", "sqlite", "DataStore", ".put(", ".delete("):
            assert forbidden not in src, f"{name} 不应包含 {forbidden}"
