"""策略代码沙箱校验（方案 4.5.1）。

硬性约束：
1. 导入白名单：只允许 backtrader / pandas / numpy / math / collections / statistics
2. 无网络/文件/子进程调用：禁止 os / sys / subprocess / socket / open / eval / exec
3. 禁止未来函数：检查引用未来 bar 价格的常见模式

用 AST 静态分析，不执行代码。
"""
from __future__ import annotations

import ast

from .models import SandboxCheckResult

__all__ = ["check_sandbox", "IMPORT_WHITELIST", "DANGEROUS_NAMES"]

IMPORT_WHITELIST = frozenset({
    "backtrader", "pandas", "numpy", "math", "collections",
    "statistics", "decimal", "itertools", "functools",
})

DANGEROUS_NAMES = frozenset({
    "os", "sys", "subprocess", "socket", "threading", "multiprocessing",
    "ctypes", "importlib", "builtins", "shutil", "pathlib",
    "urllib", "requests", "http", "ftplib", "smtplib", "telnetlib",
})

DANGEROUS_CALLS = frozenset({
    "open", "eval", "exec", "compile", "globals", "locals",
    "vars", "dir", "input", "breakpoint", "exit", "quit",
    "__import__", "system", "popen",
})


def check_sandbox(code: str) -> SandboxCheckResult:
    """综合沙箱校验。返回 SandboxCheckResult。"""
    errors: list[str] = []
    warnings: list[str] = []

    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return SandboxCheckResult(passed=False, errors=[f"语法错误：{exc}"])

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in DANGEROUS_NAMES:
                    errors.append(f"禁止导入 {alias.name}（危险模块）")
                elif root not in IMPORT_WHITELIST:
                    errors.append(f"导入 {alias.name} 不在白名单内")

        elif isinstance(node, ast.ImportFrom):
            if node.module:
                root = node.module.split(".")[0]
                if root in DANGEROUS_NAMES:
                    errors.append(f"禁止从 {node.module} 导入（危险模块）")
                elif root not in IMPORT_WHITELIST:
                    errors.append(f"从 {node.module} 导入不在白名单内")

        elif isinstance(node, ast.Call):
            func_name = _get_call_name(node)
            if func_name in DANGEROUS_CALLS:
                errors.append(f"禁止调用 {func_name}（危险函数）")

        if isinstance(node, ast.Attribute):
            attr = node.attr
            if attr in ("system", "popen", "fork", "spawn", "kill"):
                warnings.append(f"检测到属性 .{attr}，请确认无副作用")

    _check_future_function(code, errors, warnings)

    return SandboxCheckResult(
        passed=len(errors) == 0, errors=errors, warnings=warnings)


def _get_call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _check_future_function(code: str, errors: list[str], warnings: list[str]) -> None:
    """检查未来函数的常见模式。

    简化版：检查代码中是否引用了 self.data.close[1] / self.data.high[1] 等
    正偏移索引（引用未来 bar）。backtrader 中 [0] 是当前 bar，[1] 是未来 bar。
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return

    for node in ast.walk(tree):
        if (isinstance(node, ast.Subscript)
                and isinstance(node.slice, ast.Constant)
                and isinstance(node.slice.value, int)
                and node.slice.value > 0
                and isinstance(node.value, ast.Attribute)
                and node.value.attr in ("close", "open", "high", "low", "volume")):
            errors.append(
                f"未来函数：{node.value.attr}[{node.slice.value}] 引用了未来 bar "
                f"（正偏移索引，backtrader 中 [0]=当前 [1]=未来）")
