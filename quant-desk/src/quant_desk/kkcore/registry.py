"""内核服务注册表（S3 / B3-3）：按名字构造服务实例，供句柄化 RPC 调用。

句柄即服务名：同一 kkcore 进程内服务是单例，客户端重复 open 拿到同一实例。
入参按方法签名里的注解还原（pydantic 模型 / dataclass），出参统一转 JSON。
"""

from __future__ import annotations

import dataclasses
import inspect
import logging
import types
from collections.abc import Callable
from typing import Any, Union, get_args, get_origin, get_type_hints

from pydantic import BaseModel

logger = logging.getLogger(__name__)


class UnknownServiceError(KeyError):
    pass


class UnknownMethodError(AttributeError):
    pass


def _to_json(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _to_json(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, (list, tuple, set)):
        return [_to_json(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _to_json(item) for key, item in value.items()}
    return value


def _from_json(value: Any, annotation: Any) -> Any:
    if value is None or annotation is None or annotation is inspect.Parameter.empty:
        return value
    origin = get_origin(annotation)
    if origin is Union or origin is types.UnionType:
        candidates = [item for item in get_args(annotation) if item is not type(None)]
        return _from_json(value, candidates[0]) if candidates else value
    if origin in (list, tuple, set):
        args = get_args(annotation)
        item_type = args[0] if args else None
        return [_from_json(item, item_type) for item in value] if isinstance(value, list) else value
    if origin is dict:
        args = get_args(annotation)
        value_type = args[1] if len(args) == 2 else None
        return {k: _from_json(v, value_type) for k, v in value.items()} if isinstance(value, dict) else value
    if isinstance(annotation, type):
        if issubclass(annotation, BaseModel) and isinstance(value, dict):
            return annotation.model_validate(value)
        if dataclasses.is_dataclass(annotation) and isinstance(value, dict):
            return annotation(**value)
    return value


class Registry:
    def __init__(self) -> None:
        self._factories: dict[str, Callable[[], Any]] = {}
        self._instances: dict[str, Any] = {}

    def register(self, name: str, factory: Callable[[], Any]) -> None:
        self._factories[name] = factory

    def names(self) -> list[str]:
        return sorted(self._factories)

    def open(self, name: str) -> str:
        if name not in self._instances:
            if name not in self._factories:
                raise UnknownServiceError(name)
            self._instances[name] = self._factories[name]()
        return name

    async def invoke(
        self, handle: str, method: str, args: list[Any], kwargs: dict[str, Any]
    ) -> Any:
        instance = self._instances.get(handle)
        if instance is None:
            raise UnknownServiceError(handle)
        fn = getattr(instance, method, None)
        if not callable(fn):
            raise UnknownMethodError(method)
        hints = get_type_hints(fn) if getattr(fn, "__annotations__", None) else {}
        bound = inspect.signature(fn).bind(*args, **kwargs)
        bound.apply_defaults()
        for key, value in list(bound.arguments.items()):
            bound.arguments[key] = _from_json(value, hints.get(key))
        result = fn(*bound.args, **bound.kwargs)
        if inspect.isawaitable(result):
            result = await result
        return _to_json(result)

    def close_all(self) -> None:
        for name, instance in list(self._instances.items()):
            target = instance if hasattr(instance, "close") else getattr(instance, "store", None)
            closer = getattr(target, "close", None)
            if callable(closer):
                try:
                    closer()
                except Exception:  # noqa: BLE001 - 关闭失败不阻断其余服务回收
                    logger.warning("关闭内核服务 %s 失败", name, exc_info=True)
        self._instances.clear()


def default_registry() -> Registry:
    registry = Registry()

    def memory() -> Any:
        from ..config import get_settings
        from ..memory import MemoryService, MemoryStore

        return MemoryService(MemoryStore(get_settings().data_dir / "quant_desk.sqlite3"))

    registry.register("memory", memory)
    return registry
