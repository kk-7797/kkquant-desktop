"""导出 / 校验 quant-desk 的 OpenAPI 契约快照。

用法：
    python scripts/check_openapi.py            # 校验，发现破坏性变更即失败
    python scripts/check_openapi.py --update   # 重新生成快照

只调用 app.openapi()，不启动服务、不触发 lifespan，不连接行情/交易进程。
冻结清单见 ip/10-S1-契约冻结清单.md。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "docs" / "contracts" / "openapi-v1.json"
METHODS = {"get", "post", "put", "delete", "patch"}
TYPE_KEYS = ("type", "$ref", "format", "enum")


def build_spec() -> dict:
    from quant_desk.api.app import create_app

    return create_app().openapi()


def dump(spec: dict) -> str:
    return json.dumps(spec, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def operations(spec: dict) -> dict[tuple[str, str], dict]:
    result = {}
    for path, item in (spec.get("paths") or {}).items():
        for method, operation in item.items():
            if method.lower() in METHODS and isinstance(operation, dict):
                result[(path, method.lower())] = operation
    return result


def signature(operation: dict) -> tuple[dict, bool]:
    params = {}
    for parameter in operation.get("parameters") or []:
        key = (parameter.get("name"), parameter.get("in"))
        schema = parameter.get("schema") or {}
        params[key] = (bool(parameter.get("required")), tuple(schema.get(k) for k in TYPE_KEYS))
    body_required = bool((operation.get("requestBody") or {}).get("required"))
    return params, body_required


def compare(old: dict, new: dict) -> list[str]:
    problems: list[str] = []
    old_ops, new_ops = operations(old), operations(new)

    for key in sorted(set(old_ops) - set(new_ops)):
        problems.append(f"删除操作: {key[1].upper()} {key[0]}")

    for key in sorted(set(old_ops) & set(new_ops)):
        old_params, old_body = signature(old_ops[key])
        new_params, new_body = signature(new_ops[key])
        label = f"{key[1].upper()} {key[0]}"

        for param in sorted(set(old_params) - set(new_params)):
            problems.append(f"删除参数: {label} {param[1]}:{param[0]}")
        for param in sorted(set(old_params) & set(new_params)):
            old_req, old_type = old_params[param]
            new_req, new_type = new_params[param]
            if not old_req and new_req:
                problems.append(f"参数变为必填: {label} {param[1]}:{param[0]}")
            if old_type != new_type:
                problems.append(f"参数类型变化: {label} {param[1]}:{param[0]} {old_type} → {new_type}")
        if not old_body and new_body:
            problems.append(f"请求体变为必填: {label}")

        old_codes = set((old_ops[key].get("responses") or {}).keys())
        new_codes = set((new_ops[key].get("responses") or {}).keys())
        for code in sorted(old_codes - new_codes):
            problems.append(f"删除响应码: {label} {code}")

    old_schemas = (old.get("components") or {}).get("schemas") or {}
    new_schemas = (new.get("components") or {}).get("schemas") or {}
    for name in sorted(set(old_schemas) & set(new_schemas)):
        old_props = old_schemas[name].get("properties") or {}
        new_props = new_schemas[name].get("properties") or {}
        for prop in sorted(set(old_props) - set(new_props)):
            problems.append(f"删除字段: {name}.{prop}")
        for prop in sorted(set(old_props) & set(new_props)):
            old_type = tuple((old_props[prop] or {}).get(k) for k in TYPE_KEYS)
            new_type = tuple((new_props[prop] or {}).get(k) for k in TYPE_KEYS)
            if old_type != new_type:
                problems.append(f"字段类型变化: {name}.{prop} {old_type} → {new_type}")
        old_required = set(old_schemas[name].get("required") or [])
        new_required = set(new_schemas[name].get("required") or [])
        for prop in sorted(new_required - old_required):
            problems.append(f"字段变为必填: {name}.{prop}")

    for (path, method), operation in new_ops.items():
        if operation.get("deprecated") and not operation.get("x-sunset"):
            problems.append(f"弃用端点缺少 x-sunset: {method.upper()} {path}")
        if operation.get("x-sunset") and not operation.get("deprecated"):
            problems.append(f"x-sunset 未配合 deprecated: {method.upper()} {path}")

    return problems


def main(argv: list[str]) -> int:
    spec = build_spec()
    if "--update" in argv:
        SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOT.write_text(dump(spec), encoding="utf-8")
        print(f"[ok] 写入快照: {SNAPSHOT}")
        return 0

    if not SNAPSHOT.exists():
        print(f"[error] 快照不存在: {SNAPSHOT}，先执行 --update", file=sys.stderr)
        return 2

    problems = compare(json.loads(SNAPSHOT.read_text(encoding="utf-8")), spec)
    if problems:
        print("[fail] 检测到破坏性变更：", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    print(f"[ok] 契约一致: {len(operations(spec))} 个操作")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
