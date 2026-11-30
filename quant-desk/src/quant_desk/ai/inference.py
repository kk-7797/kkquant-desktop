"""模型推理：优先 ONNX（onnxruntime），缺失时降级为规则基线。

为何这样设计
------------
- 量化-desk 运行时**只做推理**，不训练。推理只需要 onnxruntime（CPU 版 ~30MB）
  + numpy，远轻于 torch。
- onnxruntime / 训练好的 .onnx 模型都可能不存在（用户还没训），此时
  ``load_predictor`` 自动退回 ``RuleBasedPredictor``——它基于均线偏离 + 动量给一个
  「占位概率」，让 API 永远有合理返回，前端不会因「没训练」而报错。
- 训练（torch）在独立脚本 ``train.py`` 里，本模块与 app 启动均不依赖 torch。
"""
from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from .features import FEATURE_NAMES, latest_window

logger = logging.getLogger(__name__)


class Predictor:
    name = "base"

    def predict(self, X: np.ndarray) -> dict[str, Any]:
        raise NotImplementedError


class RuleBasedPredictor(Predictor):
    """无模型时的降级预测：动量 + 均线偏离的软投票。

    不是真模型，仅用于在「尚未训练」阶段给前端一个可读的信号，
    避免 API 因缺少模型而 500。命中真实训练模型后此路径不再使用。
    """

    name = "rule_based"

    def predict(self, X: np.ndarray) -> dict[str, Any]:
        X = np.asarray(X, dtype=float)
        last = X[-1]
        idx = {name: i for i, name in enumerate(FEATURE_NAMES)}

        ma20_dev = float(last[idx["ma20_dev"]])
        ret = float(last[idx["ret"]])
        ret5 = float(last[idx["ret5"]])
        macd_hist = float(last[idx["macd_hist"]])
        rsi = float(last[idx["rsi14"]])  # 已是 0-1

        # 线性组合后 sigmoid
        score = 1.2 * ma20_dev + 0.6 * ret + 0.8 * ret5 + 2.0 * macd_hist + 0.3 * (rsi - 0.5)
        prob_up = float(1.0 / (1.0 + np.exp(-score)))
        signal = "buy" if prob_up > 0.55 else "sell" if prob_up < 0.45 else "hold"
        return {
            "prob_up": round(prob_up, 4),
            "signal": signal,
            "model": self.name,
            "note": "规则基线（尚未训练模型），仅供联调",
        }


class ONNXPredictor(Predictor):
    """ONNX 推理：输入 (1, window, N_FEATURES) float32，输出 (1, 1) 的涨概率 logit。"""

    name = "onnx"

    def __init__(self, path: str | Path) -> None:
        try:
            import onnxruntime as ort
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "onnxruntime 未安装，请 `pip install onnxruntime` 或设置 QD_AI_MODEL 为空走规则基线"
            ) from exc
        self.session = ort.InferenceSession(
            str(path), providers=["CPUExecutionProvider"]
        )
        self.input_name = self.session.get_inputs()[0].name

    def predict(self, X: np.ndarray) -> dict[str, Any]:
        X = np.asarray(X, dtype=np.float32)
        if X.ndim == 2:  # (window, N) → (1, window, N)
            X = X[None, ...]
        out = self.session.run(None, {self.input_name: X})[0]
        logit = float(np.asarray(out).reshape(-1)[0])
        prob_up = float(1.0 / (1.0 + np.exp(-logit)))
        signal = "buy" if prob_up > 0.55 else "sell" if prob_up < 0.45 else "hold"
        return {"prob_up": round(prob_up, 4), "signal": signal, "model": self.name}


class LGBRiskPredictor:
    """「未来大跌风险」预警：LightGBM 原生模型（tabular 上显著强于浅层 MLP）。

    为何单列一个风险模型
    --------------------
    多轮 walk-forward 样本外验证表明：把标签设为「未来 N 日涨跌方向」时，
    模型**没有可泛化 edge**（收益端 t 值不显著，换标的池即失效）。
    而把标签换成「未来 H 日内最大回撤超阈值」后，模型表现出**跨池稳健的判别力**：

    - 两个独立 13 只标的池样本外 AUC 均 ≈0.60
    - 预测风险分 5 档 → 实际大跌率严格单调（14.4%→31.6% / 12.3%→30.4%）
    - 对标签参数（thr=3%/H=5、thr=8%/H=20）稳健
    - 扩到 32 只后巩固：AUC 0.6118，分档 12.4%→32.4% 仍严格单调，
      回撤改善 +5.39pp，t=3.68（13 只池时 t=3.45）

    因此它只用于**风险预警**（提示未来回撤概率），不输出买卖方向。
    """

    name = "lgb_risk"

    def __init__(self, model_path: str | Path, meta_path: str | Path | None = None) -> None:
        try:
            import lightgbm as lgb  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "lightgbm 未安装，请 `pip install lightgbm`（风险预警为可选能力）"
            ) from exc
        self.booster = lgb.Booster(model_file=str(model_path))

        mp = Path(meta_path) if meta_path else Path(str(model_path)).with_suffix("")
        mp = Path(str(mp) + ".meta.json")
        meta: dict[str, Any] = {}
        if mp.exists():
            try:
                meta = json.loads(mp.read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                logger.warning("风险模型元信息读取失败（用默认值）：%s", exc)
        self.meta = meta
        self.window = int(meta.get("window", 30))
        self.horizon = int(meta.get("risk_horizon", 10))
        self.thr = float(meta.get("risk_thr", 0.05))
        # 训练期预测分布分位 → 线上把原始概率映射成 1-6 级风险
        self.quantiles = meta.get("quantiles") or {}

    def _level(self, p: float) -> tuple[int, str]:
        q = self.quantiles
        if not q:
            # 无分位信息时退化：直接按概率粗分
            if p < 0.20:
                return 1, "很低"
            if p < 0.35:
                return 2, "偏低"
            if p < 0.50:
                return 3, "中性"
            if p < 0.65:
                return 4, "偏高"
            if p < 0.80:
                return 5, "高"
            return 6, "很高"
        cuts = [("q20", 1, "很低"), ("q40", 2, "偏低"), ("q60", 3, "中性"),
                ("q80", 4, "偏高"), ("q90", 5, "高")]
        for key, lv, label in cuts:
            if p < float(q.get(key, 1.0)):
                return lv, label
        return 6, "很高"

    def predict_risk(self, X: np.ndarray) -> dict[str, Any]:
        """X: (window, N_FEATURES) 特征矩阵 → 风险预警结果。"""
        X = np.asarray(X, dtype=np.float32)
        if X.ndim == 3:
            X = X[0]
        flat = X.reshape(1, -1)
        p = float(self.booster.predict(flat)[0])
        level, label = self._level(p)
        return {
            "risk_prob": round(p, 4),
            "risk_level": level,
            "risk_label": label,
            "risk_horizon": self.horizon,
            "risk_thr": self.thr,
            "risk_model": self.name,
            "risk_note": (f"未来 {self.horizon} 个交易日内，回撤超过 "
                          f"{self.thr:.0%} 的概率（风险预警，非收益预测）"),
        }


def load_risk_predictor(model_path: str | Path | None) -> LGBRiskPredictor | None:
    """加载风险预警模型；模型缺失或 lightgbm 未安装则返回 None（优雅降级）。"""
    if not model_path or not Path(model_path).exists():
        return None
    try:
        return LGBRiskPredictor(model_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("风险模型加载失败，/api/ai/predict 将不含 risk 字段：%s", exc)
        return None


def load_predictor(model_path: str | Path | None) -> Predictor:
    """按路径加载 ONNX 模型；模型缺失/损坏则降级为规则基线。"""
    if model_path and Path(model_path).exists():
        try:
            return ONNXPredictor(model_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("ONNX 模型加载失败，降级规则基线：%s", exc)
    return RuleBasedPredictor()


def predict_from_rows(
    rows: Sequence[dict[str, Any]],
    predictor: Predictor,
    *,
    window: int = 30,
    scaler: dict[str, np.ndarray] | None = None,
) -> dict[str, Any]:
    """便捷封装：OHLCV 行 → 特征 → 标准化 → 预测。"""
    from .features import scale_matrix

    X = latest_window(rows, window=window)
    if scaler is not None:  # noqa: SIM108 - 两个分支各自带说明注释，保持 if/else 更易读
        X = scale_matrix(X, scaler)
    else:
        # 无 scaler 时做一次稳健裁剪，避免极端值
        X = np.clip(X, -5.0, 5.0).astype(np.float32)
    return predictor.predict(X)
