"""能力目录多来源采集器（REQ-AGT-05）。

三来源：
1. FastAPI 各服务 ``/openapi.json``（kkdate:8787 / kktrade:17800 / quant-desk:18788）；
2. ``src-tauri/src/lib.rs`` 的 ``generate_handler![...]`` IPC 注册表；
3. wang-z 控制器路由 + ``config/agent-tools/*.json`` 工具契约。

采集器只做"纯解析"，网络拉取由调用方注入或另写适配，便于单测无网络运行。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "RawRoute",
    "collect_from_openapi",
    "collect_from_tauri_lib",
    "collect_from_agent_tools",
]

_HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
_HANDLER_RE = re.compile(r"generate_handler!\s*\[(.*?)\]", re.S)
_COMMENT_RE = re.compile(r"//[^\n]*")


@dataclass
class RawRoute:
    """采集到的原始路由，尚未补全 12 字段。"""

    source_system: str
    method: str
    route: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    origin: str = "openapi"  # openapi | tauri | controller | agent_tools
    semantic_name: str = ""
    risk_level: str = ""
    required_scope: str = ""
    idempotency: str = ""
    contract_version: str = "v1"
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.source_system, self.method.upper(), self.route)


def _resolve_ref(spec: dict[str, Any], schema: Any) -> dict[str, Any]:
    """最小 ``$ref`` 展开（仅支持 ``#/components/schemas/...``）。"""
    if not isinstance(schema, dict):
        return {}
    ref = schema.get("$ref")
    if not ref or not ref.startswith("#/"):
        return schema
    node: Any = spec
    for part in ref[2:].split("/"):
        if not isinstance(node, dict) or part not in node:
            return schema
        node = node[part]
    return node if isinstance(node, dict) else schema


def collect_from_openapi(spec: dict[str, Any], source_system: str) -> list[RawRoute]:
    """解析 OpenAPI 3.x 文档为原始路由列表。"""
    routes: list[RawRoute] = []
    paths = spec.get("paths") or {}
    for route, item in paths.items():
        if not isinstance(item, dict):
            continue
        for method, op in item.items():
            if method.lower() not in _HTTP_METHODS or not isinstance(op, dict):
                continue
            input_schema: dict[str, Any] = {}
            request_body = op.get("requestBody")
            if isinstance(request_body, dict):
                content = request_body.get("content") or {}
                json_schema = (content.get("application/json") or {}).get("schema") or {}
                input_schema = _resolve_ref(spec, json_schema)
            else:
                params = op.get("parameters") or []
                props: dict[str, Any] = {}
                required: list[str] = []
                for param in params:
                    if not isinstance(param, dict):
                        continue
                    if param.get("in") in ("query", "path", "header"):
                        props[param.get("name", "?")] = _resolve_ref(
                            spec, param.get("schema") or {"type": "string"})
                        if param.get("required"):
                            required.append(param.get("name", "?"))
                if props:
                    input_schema = {"type": "object", "properties": props, "required": required}
            responses = op.get("responses") or {}
            ok_resp = responses.get("200") or responses.get(200) or {}
            out_schema = ((ok_resp.get("content") or {}).get("application/json") or {}).get(
                "schema") or {}
            routes.append(RawRoute(
                source_system=source_system,
                method=method.upper(),
                route=route,
                input_schema=input_schema or {},
                output_schema=_resolve_ref(spec, out_schema) or {},
                origin="openapi",
                semantic_name=op.get("operationId") or op.get("summary") or f"{method} {route}",
                raw=op,
            ))
    return routes


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def collect_from_tauri_lib(text: str, source_system: str = "kkquant-desktop") -> list[RawRoute]:
    """解析 Rust ``generate_handler![...]`` 内的 Tauri 命令清单。"""
    names: list[str] = []
    for block in _HANDLER_RE.findall(text or ""):
        block = _COMMENT_RE.sub("", block)
        for item in block.split(","):
            name = item.strip()
            if not name:
                continue
            # 允许 ``commands::foo`` 这类路径写法，取末段命令名。
            names.append(name.split("::")[-1])
    routes: list[RawRoute] = []
    for name in _dedupe(names):
        routes.append(RawRoute(
            source_system=source_system,
            method="IPC",
            route=f"tauri://ipc/{name}",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            origin="tauri",
            semantic_name=name,
        ))
    return routes


def collect_from_agent_tools(tools: list[dict[str, Any]],
                             source_system: str = "wang-z") -> list[RawRoute]:
    """解析 wang-z ``config/agent-tools/*.json`` 工具契约。"""
    routes: list[RawRoute] = []
    for tool in tools or []:
        if not isinstance(tool, dict):
            continue
        name = tool.get("name") or tool.get("id") or ""
        if not name:
            continue
        backend = tool.get("backend") or {}
        route = backend.get("route") or backend.get("path") or name
        method = str(backend.get("method") or "POST").upper()
        schema = tool.get("inputSchema") or tool.get("parameters") or {"type": "object"}
        routes.append(RawRoute(
            source_system=source_system,
            method=method,
            route=route,
            input_schema=schema,
            output_schema=tool.get("outputSchema") or {},
            origin="agent_tools",
            semantic_name=tool.get("description") or name,
            risk_level=tool.get("riskLevel") or tool.get("risk") or "",
            required_scope=tool.get("scope") or tool.get("required_scope") or "",
            idempotency=tool.get("idempotency") or "",
            contract_version=str(tool.get("version") or tool.get("contract_version") or "v1"),
            raw=tool,
        ))
    return routes
