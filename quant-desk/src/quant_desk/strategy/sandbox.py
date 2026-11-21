"""策略代码沙箱校验（方案 4.5.1）。

硬性约束：
1. 不允许 import：回测/运行只注入 ``bt`` 命名空间（历史模板的
   ``import backtrader as bt`` 由加载器剥掉后放行）。这里曾放行
   pandas/numpy 白名单，但加载器 exec 时根本没有 ``__import__``，结果是
   "保存能过、回测才报安全审计失败"，用户拿不到可解释的反馈——现在两边统一。
2. 无网络/文件/子进程调用：禁止 os / sys / subprocess / socket / open / eval / exec
3. 禁止未来函数：检查引用未来 bar 价格的常见模式

用 AST 静态分析，不执行代码。
"""
from __future__ import annotations

import ast
import re

from .models import SandboxCheckResult

__all__ = ["check_sandbox", "IMPORT_WHITELIST", "DANGEROUS_NAMES"]

# 白名单只用于兼容旧调用方读取；实际策略代码不允许 import（见模块说明第 1 条）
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

# 唯一放行的历史语句：模板首行的 `import backtrader as bt`（加载器会剥掉）
_LEGACY_BT_IMPORT = re.compile(r"^\s*import\s+backtrader(\s+as\s+bt)?\s*$")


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
                line = getattr(node, "lineno", "?")
                if _is_legacy_bt_import(alias, code):
                    continue
                root = alias.name.split(".")[0]
                if root in DANGEROUS_NAMES:
                    errors.append(f"禁止导入 {alias.name}（危险模块），line {line}")
                else:
                    errors.append(
                        f"策略代码不允许 import {alias.name}（line {line}）：回测/运行只注入 bt，"
                        f"需要指标计算请用 backtrader 的 Ind/LineSeries，或把计算写进策略逻辑；"
                        f"唯一定义策略类的历史写法 `import backtrader as bt` 可保留")

        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            line = getattr(node, "lineno", "?")
            errors.append(
                f"策略代码不允许 from {module} import（line {line}）："
                f"回测/运行只注入 bt 命名空间，没有任何 import 能力")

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


def _is_legacy_bt_import(alias: ast.alias, code: str) -> bool:
    """`import backtrader as bt` 且整行就是这个语句时放行（加载器会剥掉这一行）。"""
    if alias.name != "backtrader":
        return False
    for line in code.splitlines():
        if _LEGACY_BT_IMPORT.match(line):
            return True
    return False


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
