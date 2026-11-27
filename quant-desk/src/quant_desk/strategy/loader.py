"""策略代码安全加载器（方案 4.5.1）。

将用户/AI 生成的策略代码字符串加载为 backtrader 策略类，供回测引擎执行。

安全前提：调用方必须先用 check_sandbox() 校验代码，再调用本加载器。
本加载器在受限命名空间中 exec 代码，只暴露 backtrader 和纯数据模块。
"""
from __future__ import annotations

import ast
import builtins
import logging
import re
import sys
import types
from typing import Any, Optional

logger = logging.getLogger(__name__)

__all__ = ["load_strategy_class", "StrategyLoadError", "ast_audit"]

# 优先复用 quant-engine 的 AST 审计（与其沙箱同源）；无法 import 时回退到
# 本文件内自包含的 ast_audit 实现，保证 exec 前一定做静态安全审计。
try:  # pragma: no cover - 依赖 quant-engine 是否在路径中
    from quant.sandbox.SandboxedStrategyExecutor import (  # type: ignore[import-not-found]
        ast_audit as _engine_ast_audit,
    )
except Exception:  # noqa: BLE001
    _engine_ast_audit = None


# 危险属性/调用名（沙箱逃逸与 RCE 路径）：AST 审计阶段直接拒绝
_AST_DANGEROUS_NAMES = frozenset({
    "os", "subprocess", "sys", "shutil", "socket", "pathlib", "pickle",
    "ctypes", "builtins", "importlib", "multiprocessing", "io", "codecs",
})
_AST_DANGEROUS_ATTRS = frozenset({
    "__class__", "__subclasses__", "__globals__", "__builtins__",
    "__code__", "__func__", "__self__", "__bases__", "__mro__",
    "__dict__", "__import__", "__getattribute__", "__setattr__",
    "__delattr__", "__reduce__", "__reduce_ex__", "__pickle__",
    "__deepcopy__", "__init_subclass__", "__build_class__",
})
_AST_DANGEROUS_CALLS = frozenset({
    "eval", "exec", "open", "compile", "__import__", "input", "exit", "quit",
})

# 历史模板（W5-2 之前）生成的代码首行带 `import backtrader as bt`，而 exec 命名空间
# 里没有 __import__、audit 也拒绝任何 import。这里只放行这一种固定语句：
# 整行匹配则剥掉，其余 import 仍然一律拒绝。
_LEGACY_BT_IMPORT = re.compile(r"^\s*import\s+backtrader(\s+as\s+bt)?\s*$")

# 策略类需要有 __module__，且 backtrader 的 metabase 会去 sys.modules 里查这个模块名。
# 用一个常驻的轻量命名空间模块承接，避免 KeyError: 'kd_strategy_sandbox'。
_SANDBOX_MODULE = "quant_desk_strategy_sandbox"


def _sandbox_module() -> types.ModuleType:
    mod = sys.modules.get(_SANDBOX_MODULE)
    if mod is None:
        mod = types.ModuleType(_SANDBOX_MODULE)
        mod.__doc__ = "quant-desk 策略沙箱的命名空间模块（只用于让策略类有归属模块）"
        sys.modules[_SANDBOX_MODULE] = mod
    return mod


def strip_legacy_bt_import(code: str) -> str:
    """剥掉历史模板遗留的 backtrader 导入行（仅此一种，其余 import 不动）。"""
    lines = code.splitlines()
    kept = [ln for ln in lines if not _LEGACY_BT_IMPORT.match(ln)]
    return "\n".join(kept)


def ast_audit(tree: ast.AST) -> Optional[str]:
    """AST 白名单审计（安全红线）。

    拒绝 import 语句、危险模块名/调用名（open/os/subprocess/eval/exec 等）、
    危险属性访问（``__class__``/``__subclasses__`` 等逃逸路径）以及通过
    ``getattr``/``setattr``/``hasattr`` 间接访问危险属性的行为。

    间接访问的判定是"属性名必须是字面量"：动态拼接属性名（getattr(x, a + b)）
    直接拒绝，否则黑名单可以被 ``"__cla" + "ss__"`` 这类写法绕过。

    返回拒绝原因字符串；通过返回 ``None``。
    """
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return (f"策略沙箱禁止 import 语句 (line {getattr(node, 'lineno', '?')})；"
                    f"策略代码只允许使用注入的 bt 命名空间")
        if isinstance(node, ast.Attribute) and node.attr in _AST_DANGEROUS_ATTRS:
            return (f"策略沙箱禁止访问属性 '{node.attr}' "
                    f"(line {getattr(node, 'lineno', '?')})")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in ("getattr", "setattr", "delattr", "hasattr"):
            # 只允许**字面量**属性名。曾经这里只看"常量参数里是否含危险属性"：
            # getattr(x, "__cla" + "ss__") 参数是 BinOp，直接绕过了黑名单，
            # 顺着 object.__subclasses__ → __globals__ 就能拿回完整 builtins（RCE）。
            # 现在动态属性名一律拒绝，黑名单从"举例"变成"穷举"才有意义。
            attr_arg = node.args[1] if len(node.args) > 1 else None
            if attr_arg is not None and not (
                    isinstance(attr_arg, ast.Constant) and isinstance(attr_arg.value, str)):
                return (f"策略沙箱禁止 {node.func.id} 使用动态属性名 "
                        f"(line {getattr(node, 'lineno', '?')})")
            if isinstance(attr_arg, ast.Constant) and attr_arg.value in _AST_DANGEROUS_ATTRS:
                return (f"策略沙箱禁止通过 {node.func.id} 访问属性 '{attr_arg.value}' "
                        f"(line {getattr(node, 'lineno', '?')})")
        if isinstance(node, ast.Name):
            if node.id in _AST_DANGEROUS_NAMES:
                return (f"策略沙箱禁止使用名称 '{node.id}' "
                        f"(line {getattr(node, 'lineno', '?')})")
            if node.id in _AST_DANGEROUS_CALLS:
                return (f"策略沙箱禁止调用 '{node.id}' "
                        f"(line {getattr(node, 'lineno', '?')})")
    return None


class StrategyLoadError(RuntimeError):
    """策略代码加载失败。"""


# 允许暴露给策略代码的 builtins（最小集合）
_SAFE_BUILTINS = {
    name: getattr(builtins, name)
    for name in (
        "abs", "all", "any", "bool", "dict", "enumerate", "filter", "float",
        "int", "len", "list", "map", "max", "min", "range", "round",
        "set", "sorted", "str", "sum", "tuple", "zip", "True", "False",
        "None", "isinstance", "issubclass", "hasattr", "getattr",
        # 定义 class 语句时必须由 __build_class__ 参与，缺了它 exec 直接
        # NameError（历史上所有模板策略的自动回测都失败在这里）
        "__build_class__",
    )
    if hasattr(builtins, name)
}


def load_strategy_class(code: str) -> type:
    """加载策略代码，返回 backtrader 策略类。

    步骤：
    1. 尝试 import backtrader
    2. 在受限命名空间 exec 代码
    3. 找到 bt.Strategy 的子类
    4. 返回第一个找到的策略类

    抛出 StrategyLoadError 表示加载失败（语法错误、无策略类等）。
    """
    try:
        import backtrader as bt  # noqa: PLC0415
    except ImportError as exc:
        logger.warning("策略加载时 backtrader 导入失败：%s: %s", type(exc).__name__, exc)
        raise StrategyLoadError(
            "本机回测组件不可用：backtrader 没能加载。"
            "请打开「设置 → 本机引擎」点「一键修复」，装好后重新点一次回测。"
        ) from exc

    namespace: dict[str, Any] = {
        "__builtins__": _SAFE_BUILTINS,
        "__name__": _sandbox_module().__name__,
        "bt": bt,
    }
    # 历史模板代码首行的 `import backtrader as bt` 先剥掉：exec 命名空间没有
    # __import__，且 audit 拒绝一切 import。只放行这一种固定语句。
    code = strip_legacy_bt_import(code)
    # 安全审计：AST 白名单先于 exec，拒绝 import/危险属性/危险调用（RCE 逃逸路径）。
    # 优先用 quant-engine 的 ast_audit（同源），否则用本文件自包含实现。
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise StrategyLoadError(f"策略代码语法错误：{exc}") from exc
    audit_fn = _engine_ast_audit or ast_audit
    audit_error = audit_fn(tree)
    if audit_error:
        raise StrategyLoadError(f"策略代码未通过安全审计：{audit_error}")
    try:
        exec(code, namespace)  # noqa: S102 — 已通过 AST 安全审计
    except SyntaxError as exc:
        raise StrategyLoadError(f"策略代码语法错误：{exc}") from exc
    except Exception as exc:
        raise StrategyLoadError(f"策略代码执行失败：{exc}") from exc

    # 找 bt.Strategy 的子类
    strategy_class = None
    for obj in namespace.values():
        if (isinstance(obj, type)
                and issubclass(obj, bt.Strategy)
                and obj is not bt.Strategy):
            strategy_class = obj
            break

    if strategy_class is None:
        raise StrategyLoadError(
            "策略代码中未找到 backtrader 策略类（需定义 class Xxx(bt.Strategy)）")

    logger.info("策略类加载成功：%s", strategy_class.__name__)
    return strategy_class


def make_strategy_factory(code: str):
    """生成与 backtest 引擎 _strategy_factory 兼容的工厂函数。

    返回的函数签名为 factory(bt, **params) -> 策略类。
    params 通过「派生一个带覆盖参数的子类」注入（bt 元类会自动与父类默认值合并），
    不改父类本身，也不碰 bt 参数类的内部结构——历史上直接给 `.params` 赋 dict 会
    在 cerebro.addstrategy 里炸 ``'dict' object has no attribute '_derive'``。
    """
    strategy_class = load_strategy_class(code)
    cache: dict[tuple[tuple[str, Any], ...], type] = {}

    def factory(bt: Any, **params: Any) -> type:
        if not params:
            return strategy_class
        key = tuple(sorted((str(k), v) for k, v in params.items()))
        cached = cache.get(key)
        if cached is not None:
            return cached
        derived = type(strategy_class.__name__,
                       (strategy_class,), {"params": dict(params)})
        cache[key] = derived
        return derived

    return factory
