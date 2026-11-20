"""W5-3：版本 diff（旧/新参数对照）与逐项回滚。

设计要点：
1. **diff 只看参数与代码两类东西**。参数里 `template` 是来源标记、`assumptions` 是回测前提，
   三者分开呈现，否则用户会把"模板没变"和"假设变了"混成一条。
2. **逐项回滚必须重生成代码**。策略代码里参数是写死的（`params = dict(fast=5, slow=20)`），
   只改 `params_json` 会造成"参数显示 5/20、实际跑的是 10/60"——这是最坏的一种静默不一致。
   所以只有模板来源已知（`params["template"]` 在 `TEMPLATES` 里）才能逐项回滚参数；
   否则明确拒绝，只允许整版回滚。
3. **每次逐项回滚都产生新版本**，不回写旧版本。回滚也是一次改动，要留痕。
"""
from __future__ import annotations

import difflib
from typing import Any, Literal

from pydantic import BaseModel, Field

from .draft import ASSUMPTION_SPECS
from .models import SandboxCheckResult, Strategy, StrategyVersion
from .sandbox import check_sandbox
from .templates import TEMPLATES, generate_from_template

__all__ = [
    "CodeDiffLine",
    "ItemRollbackResult",
    "ParamDiffItem",
    "VersionDiff",
    "apply_item_rollback",
    "diff_versions",
]

_ASSUMPTION_KEYS = tuple(spec["key"] for spec in ASSUMPTION_SPECS)
_ASSUMPTION_LABELS = {spec["key"]: spec["label"] for spec in ASSUMPTION_SPECS}


class ParamDiffItem(BaseModel):
    key: str
    label: str
    old: Any = None
    new: Any = None
    changed: bool = False
    # params=模板参数；assumptions=回测前提；meta=来源标记
    group: Literal["params", "assumptions", "meta"] = "params"
    restorable: bool = False


class CodeDiffLine(BaseModel):
    kind: Literal["+", "-", " "] = " "
    text: str


class VersionDiff(BaseModel):
    strategy_id: str
    from_version: int
    to_version: int
    params: list[ParamDiffItem] = Field(default_factory=list)
    code_changed: bool = False
    code_lines: list[CodeDiffLine] = Field(default_factory=list)
    code_truncated: bool = False
    restorable: bool = False
    restorable_reason: str = ""
    changed_count: int = 0


class ItemRollbackResult(BaseModel):
    ok: bool
    strategy: dict[str, Any] | None = None
    applied: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)
    code: str = ""
    sandbox: SandboxCheckResult | None = None
    error: str = ""


def _label(key: str, template: str | None) -> str:
    if key in _ASSUMPTION_LABELS:
        return _ASSUMPTION_LABELS[key]
    if template and template in TEMPLATES:
        meta = TEMPLATES[template].params.get(key)
        if meta and meta.get("label"):
            return str(meta["label"])
    return key


def _split_params(params: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], Any]:
    """拆成（模板参数，假设，模板来源）。"""
    template = params.get("template")
    assumptions = params.get("assumptions") or {}
    rest = {k: v for k, v in params.items()
            if k not in ("template", "assumptions")}
    return rest, dict(assumptions), template


def diff_versions(strategy: Strategy, old: StrategyVersion,
                  new: StrategyVersion) -> VersionDiff:
    """对照两个版本：参数逐项、假设逐项、代码行级。"""
    old_params, old_assumptions, old_template = _split_params(old.params or {})
    new_params, new_assumptions, new_template = _split_params(new.params or {})
    template = new_template or old_template
    template_known = bool(template and template in TEMPLATES)

    items: list[ParamDiffItem] = []
    for key in sorted(set(old_params) | set(new_params)):
        o, n = old_params.get(key), new_params.get(key)
        items.append(ParamDiffItem(
            key=key, label=_label(key, template), old=o, new=n,
            changed=o != n, group="params", restorable=template_known))
    for key in _ASSUMPTION_KEYS:
        o, n = old_assumptions.get(key), new_assumptions.get(key)
        items.append(ParamDiffItem(
            key=key, label=_label(key, template), old=o, new=n,
            changed=o != n, group="assumptions", restorable=True))
    if old_template != new_template:
        items.append(ParamDiffItem(
            key="template", label="模板来源", old=old_template, new=new_template,
            changed=True, group="meta", restorable=False))

    code_changed = old.code != new.code
    code_lines: list[CodeDiffLine] = []
    truncated = False
    if code_changed:
        diff = list(difflib.unified_diff(
            old.code.splitlines(), new.code.splitlines(),
            fromfile=f"v{old.version}", tofile=f"v{new.version}", lineterm="", n=2))
        if len(diff) > 60:
            diff, truncated = diff[:60], True
        for line in diff:
            if line.startswith("+++") or line.startswith("---"):
                continue
            if line.startswith("+"):
                code_lines.append(CodeDiffLine(kind="+", text=line[1:]))
            elif line.startswith("-"):
                code_lines.append(CodeDiffLine(kind="-", text=line[1:]))
            elif line.startswith("@@"):
                code_lines.append(CodeDiffLine(kind=" ", text=line))
            else:
                code_lines.append(CodeDiffLine(kind=" ", text=line[1:]))

    return VersionDiff(
        strategy_id=strategy.id,
        from_version=old.version,
        to_version=new.version,
        params=items,
        code_changed=code_changed,
        code_lines=code_lines,
        code_truncated=truncated,
        restorable=template_known,
        restorable_reason="" if template_known else
        "该策略没有可用的模板来源（params.template 缺失或未知），"
        "逐项回滚会让参数与代码不一致；请整版回滚。",
        changed_count=sum(1 for i in items if i.changed),
    )


def apply_item_rollback(strategy: Strategy, old: StrategyVersion,
                        keys: list[str]) -> ItemRollbackResult:
    """把旧版本里指定的参数/假设逐项恢复，生成新版本（不回写历史）。"""
    old_params, old_assumptions_old, template = _split_params(old.params or {})
    template = template or (strategy.params or {}).get("template")
    current_assumptions = dict((strategy.params or {}).get("assumptions") or {})
    keys = [k for k in (keys or []) if k]

    known_template_params = set(TEMPLATES[template].params) if template in TEMPLATES else set()
    wanted_assumptions = [k for k in keys if k in _ASSUMPTION_KEYS]
    if template in TEMPLATES:
        wanted_params = [k for k in keys if k in known_template_params]
    else:
        # 模板未知时，除了假设之外的项都按"参数"看待，才能给出准确拒绝原因
        wanted_params = [k for k in keys
                         if k not in _ASSUMPTION_KEYS and k != "template"]
    skipped = [k for k in keys
               if k not in wanted_params and k not in wanted_assumptions]

    if wanted_params and template not in TEMPLATES:
        return ItemRollbackResult(
            ok=False, applied=[], skipped=skipped, error=(
                "该策略没有可用的模板来源，无法逐项回滚参数（会把参数和代码改岔）；请整版回滚。"))

    for key in wanted_params:
        if key not in old_params:
            skipped.append(key)
    for key in wanted_assumptions:
        if key not in old_assumptions_old:
            skipped.append(key)

    # 从**完整** params 起改：只替换选中的项，template 与 assumptions 必须原样留着，
    # 否则一次参数回滚会把回测前提和来源标记一起冲掉（v1 vs v3 会凭空多出 7 项差异）
    new_params = dict(strategy.params or {})
    for key in wanted_params:
        new_params[key] = old_params[key]
    for key in wanted_assumptions:
        current_assumptions[key] = old_assumptions_old[key]
    new_params["assumptions"] = current_assumptions

    applied = [k for k in wanted_params if k in old_params] + \
              [k for k in wanted_assumptions if k in old_assumptions_old]

    code = strategy.code
    warnings: list[str] = []
    if applied and template in TEMPLATES:
        # 参数写死在代码里，必须按模板重新生成，否则回测跑的还是旧参数
        code, _explanation = generate_from_template(
            template, {k: new_params[k] for k in known_template_params if k in new_params})
        sandbox = check_sandbox(code)
        if not sandbox.passed:
            return ItemRollbackResult(
                ok=False, applied=[], skipped=skipped, params=new_params, code=code,
                sandbox=sandbox,
                error=f"回滚后生成的代码没通过沙箱，已阻止：{'; '.join(sandbox.errors)}")
    else:
        sandbox = check_sandbox(code)

    if not applied:
        return ItemRollbackResult(
            ok=False, applied=[], skipped=skipped, params=new_params, code=code,
            sandbox=sandbox, error="没有可回滚的项（选中的项在旧版本里不存在）")

    if wanted_assumptions and not wanted_params:
        warnings.append("只回滚了回测假设：代码未变，但参数里的假设变了")

    return ItemRollbackResult(
        ok=True, applied=applied, skipped=skipped, params=new_params, code=code,
        sandbox=sandbox, error="")
