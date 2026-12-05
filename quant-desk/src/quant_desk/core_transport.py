"""内核 HTTP 通道（S3 / B3）。

``QD_CORE_MODE=http`` 时，门面里已远程化的能力改由 kkcore 提供；默认 inproc
行为不变。本模块只做传输，不含业务逻辑。
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import json
import os
import urllib.error
import urllib.request
from enum import Enum
from pathlib import Path
from typing import Any

DEFAULT_URL = "http://127.0.0.1:8791"


class CoreTransportError(RuntimeError):
    """kkcore 不可达，或返回结构不符合约定。"""


class CoreRpcError(RuntimeError):
    """kkcore 内的业务异常：跨进程只剩类型名与错误码，由各代理翻译成本地异常类。"""

    def __init__(self, type_name: str, message: str,
                 extra: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.type_name = type_name
        self.message = message
        self.extra = dict(extra or {})


def core_mode() -> str:
    mode = os.environ.get("QD_CORE_MODE", "inproc").strip().lower()
    return "http" if mode == "http" else "inproc"


def core_url() -> str:
    return os.environ.get("QD_CORE_URL", DEFAULT_URL).rstrip("/")


def call(path: str, payload: dict[str, Any], timeout: float = 5.0) -> Any:
    """POST 一个 JSON 请求到 kkcore，返回信封里的 ``result``。"""
    if core_mode() != "http":
        raise CoreTransportError("当前为 inproc 模式，不应走内核 HTTP 通道")
    request = urllib.request.Request(
        core_url() + path,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read() or b"{}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise CoreTransportError(f"内核服务调用失败（{path}）：{str(exc)[:160]}") from exc
    if not isinstance(data, dict) or not data.get("ok"):
        error = data.get("error") if isinstance(data, dict) else None
        typed = _typed_business_error(error)
        if typed is not None:
            raise typed
        if isinstance(error, dict) and error.get("type") == "ValueError":
            raise ValueError(str(error.get("msg") or ""))
        if isinstance(error, dict) and error.get("code"):
            # 带错误码的业务异常（如 StrategyControlError）：端点要按 code/status 回错误
            extra = {key: value for key, value in error.items()
                     if key not in ("type", "msg")}
            raise CoreRpcError(str(error.get("type") or "CoreError"),
                               str(error.get("msg") or ""), extra)
        raise CoreTransportError(f"内核返回异常（{path}）：{str(data)[:160]}")
    return data.get("result")


def _typed_business_error(error: Any) -> Exception | None:
    """把内核回传的契约异常还原成客户端可 catch 的类型。

    只有契约层公开的异常在这里翻译；带错误码的仍走 ``CoreRpcError``，
    交给各代理翻译成自己的业务异常。
    """
    if not isinstance(error, dict):
        return None
    from .contracts.strategy import AssumptionsMissing, DraftClarifyError

    message = str(error.get("msg") or "")
    type_name = error.get("type")
    if type_name == "DraftClarifyError":
        return DraftClarifyError(
            [str(item) for item in error.get("questions") or []],
            [str(item) for item in error.get("recognized") or []],
        )
    if type_name == "AssumptionsMissing":
        return AssumptionsMissing(
            [str(item) for item in error.get("missing") or []],
            [str(item) for item in error.get("labels") or []],
        )
    if type_name in ("AdviceStateError", "StrategyStateError"):
        # 两个类都继承 ValueError，语义一致；具体类型由调用方按需转换
        return ValueError(message)
    return None


def _jsonable(value: Any) -> Any:
    """入参转 JSON：pydantic 模型、dataclass、容器、日期与枚举。"""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (_dt.datetime, _dt.date)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        return {str(key): _jsonable(item) for key, item in dump(mode="json").items()}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _jsonable(getattr(value, field.name))
            for field in dataclasses.fields(value)
        }
    raise CoreTransportError(f"入参无法序列化为 JSON：{type(value).__name__}")


def open_handle(name: str) -> str:
    """在 kkcore 里打开（或复用）一个服务实例，返回句柄。"""
    payload = call("/v1/handles", {"name": name})
    return str((payload or {}).get("handle") or name)


def rpc(handle: str, method: str, *args: Any, **kwargs: Any) -> Any:
    """按方法名调用 kkcore 内的服务实例。"""
    return call(
        "/v1/rpc",
        {
            "handle": handle,
            "method": method,
            "args": [_jsonable(item) for item in args],
            "kwargs": {key: _jsonable(item) for key, item in kwargs.items()},
        },
    )
