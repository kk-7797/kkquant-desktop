"""敏感要素复述确认（REQ-AGT-26）。

指令含证券代码/金额/数量/账号等敏感要素时逐项复述确认；同音歧义
（"六零零五幺九"/"600519"、"十手"/"十股"）要求用户复述或改文本；
ASR 低置信置 ``needs_retell`` 且不进入确认单。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import VoiceTranscript

__all__ = ["DEFAULT_CONFIDENCE_THRESHOLD", "RetellResult", "RetellService"]

DEFAULT_CONFIDENCE_THRESHOLD = 0.6

_CODE_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
_QTY_RE = re.compile(r"(\d+)\s*(股|手)")
_AMOUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*元")
_ACCOUNT_RE = re.compile(r"账户[：:\s]?([A-Za-z0-9_\u4e00-\u9fff]{1,12})")
# 连续中文数字（零/一/二…/幺）作为数字读法，属同音歧义高风险。
_CHINESE_DIGIT_RUN = re.compile(r"[零一二三四五六七八九幺]{2,}")


@dataclass
class RetellResult:
    needs_retell: bool = False
    question: str = ""
    sensitive: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


class RetellService:
    def __init__(self, confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD) -> None:
        self.confidence_threshold = confidence_threshold

    def check(self, transcript: VoiceTranscript) -> RetellResult:
        text = transcript.text or ""
        sensitive: list[str] = []
        reasons: list[str] = []

        code_match = _CODE_RE.search(text)
        if code_match:
            sensitive.append(f"证券代码 {code_match.group(1)}")
        qty_match = _QTY_RE.search(text)
        if qty_match:
            sensitive.append(f"数量 {qty_match.group(1)} {qty_match.group(2)}")
        amount_match = _AMOUNT_RE.search(text)
        if amount_match:
            sensitive.append(f"金额 {amount_match.group(1)} 元")
        account_match = _ACCOUNT_RE.search(text)
        if account_match:
            sensitive.append(f"账户 {account_match.group(1)}")

        if _CHINESE_DIGIT_RUN.search(text):
            reasons.append("同音数字歧义")
        if "十手" in text or "十股" in text:
            reasons.append("手/股歧义")
        if transcript.confidence < self.confidence_threshold:
            reasons.append("ASR 低置信")

        if not sensitive and not reasons:
            return RetellResult()

        question = "请确认：" + "，".join(sensitive) if sensitive else "请复述，或改用文本输入"
        if reasons:
            question += f"（{'、'.join(reasons)}）"
        return RetellResult(needs_retell=True, question=question,
                            sensitive=sensitive, reasons=reasons)
