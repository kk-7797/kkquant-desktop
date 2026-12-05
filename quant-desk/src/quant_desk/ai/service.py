"""AI 推理引擎：编排「行情拉取 → 特征 → 预测」并对外暴露 async 接口。

仅依赖本包的 features / inference（numpy + 可选 onnxruntime），不引入 torch，
因此可以在 quant-desk 主进程中长期驻留、随 REST/WS 实时调用。
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from ..config import AIConfig
from .features import latest_window, load_scaler, scale_matrix
from .inference import RuleBasedPredictor, load_predictor, load_risk_predictor
from .risk_advice import position_advice

logger = logging.getLogger(__name__)

# 预测结果缓存：symbol -> (ts, result)，TTL 内复用，降低实时推理开销
_CACHE_TTL_SECS = 60.0


class AIEngine:
    def __init__(self, cfg: AIConfig, market_service: object) -> None:
        self.cfg = cfg
        self.market = market_service
        self.predictor = RuleBasedPredictor()
        self.scaler: dict[str, np.ndarray] | None = None
        self.model_meta: dict[str, object] | None = None
        # 风险预警为可选能力：模型缺失或 lightgbm 未装时为 None，接口不含 risk 字段
        self.risk_predictor = None
        self._cache: dict[str, tuple[float, dict[str, object]]] = {}

    # --- 模型加载 -----------------------------------------------------------

    @staticmethod
    def _load_meta(model_path: Path) -> dict[str, object] | None:
        """读训练时写的 `<model>.meta.json`；缺失/损坏返回 None 并回退 env 默认值。"""
        mp = model_path.with_suffix(".meta.json")
        if not mp.exists():
            logger.warning("模型元数据缺失（%s）：window/horizon 回退 env 默认值", mp)
            return None
        try:
            return json.loads(mp.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            logger.warning("模型元数据读取失败（回退 env 默认值）：%s", exc)
            return None

    def load_default_model(self) -> None:
        """启动时尝试加载 ONNX 模型与配套 scaler；缺失则保持规则基线。"""
        if not self.cfg.model_path:
            logger.info("未配置 QD_AI_MODEL，AI 推理使用规则基线")
            return
        model_path = Path(self.cfg.model_path)
        self.predictor = load_predictor(model_path)
        scaler_path = model_path.with_suffix(".scaler.json")
        self.scaler = load_scaler(scaler_path)
        # 血缘元数据：训练时写的 .meta.json，优先采用其中的 window/horizon，
        # 避免模型换了一版而推理仍按 env 默认窗口切片（特征口径对不上）。
        self.model_meta = self._load_meta(model_path)
        if self.scaler is None:
            logger.warning("scaler 未找到（%s），推理将做裁剪归一", scaler_path)
        logger.info("AI 推理模型已加载：%s（version=%s）", self.predictor.name,
                    (self.model_meta or {}).get("model_version") or "unknown")

        # 风险预警模型（可选）：LightGBM 树模型，不需要 scaler
        self.risk_predictor = load_risk_predictor(getattr(self.cfg, "risk_model_path", None))
        if self.risk_predictor is not None:
            logger.info("风险预警模型已加载：%s（未来 %d 日回撤 > %.0f%%）",
                        self.risk_predictor.name, self.risk_predictor.horizon,
                        self.risk_predictor.thr * 100)
        else:
            logger.info("未启用风险预警模型（QD_AI_RISK_MODEL 缺失或 lightgbm 未装）")

    # --- 预测 ---------------------------------------------------------------

    def plan(self, *, count: int | None = None,
             horizon: int | None = None) -> dict[str, int]:
        """算一次预测要取多少根 K 线（取数口径由内核给定）。

        窗口与周期以训练时落盘的 ``.meta.json`` 为准：模型换版后 env 默认窗口可能
        与训练口径不一致，那会让 scaler 与输入维度错位。``need`` 多留 ``horizon``
        天余量，确保 ``latest_window`` 有足够历史。
        """
        meta = self.model_meta or {}
        window = int(meta.get("window") or self.cfg.feature_window)
        horizon = horizon or int(
            meta.get("horizon") or meta.get("risk_horizon") or self.cfg.horizon)
        return {"window": window, "horizon": horizon,
                "need": count or (window + horizon + 10)}

    async def risk_enabled(self) -> bool:
        """风险预警模型是否可用（``/api/ai/risk-scan`` 的面板开关）。"""
        return self.risk_predictor is not None

    async def predict(
        self,
        market: str,
        code: str,
        *,
        count: int | None = None,
        horizon: int | None = None,
        base_pct: float = 100.0,
    ) -> dict[str, object]:
        """端到端预测：拉 K 线 → 特征 → 推理 → 结果。

        http 模式下行情在客户端、计算在内核，客户端按 ``plan()`` 的 ``need`` 取数后
        调 ``predict_rows``；inproc 走的是同一条路径，行为与拆分前一致。行情不可用时
        由调用方捕获 ``MarketUnavailable`` 转成 503。
        """
        plan = self.plan(count=count, horizon=horizon)
        source, rows = await self.market.klines(
            market, code, count=plan["need"], interval="day"
        )
        return self.predict_rows(
            rows, market, code, source=source, horizon=plan["horizon"],
            base_pct=base_pct)

    def predict_rows(
        self,
        rows: Sequence[dict[str, Any]],
        market: str,
        code: str,
        *,
        source: str = "",
        horizon: int | None = None,
        base_pct: float = 100.0,
    ) -> dict[str, object]:
        """纯计算：OHLCV 行 → 特征 → 推理 → 结果（不碰行情网关）。

        返回含 ``prob_up / signal / model / source`` 的字典；启用风险模型时额外
        返回 ``risk_*`` 与 ``position_*``（仓位建议）。
        """
        meta = self.model_meta or {}
        # 特征窗口以**训练时落盘的为准**：模型换版后 env 默认窗口可能与训练口径不一致，
        # 那会让 scaler 与输入维度错位（历史上就因此静默降级为规则基线）。
        window = int(meta.get("window") or self.cfg.feature_window)
        horizon = horizon or int(meta.get("horizon") or meta.get("risk_horizon") or self.cfg.horizon)

        X = latest_window(rows, window=window)
        raw_X = X.copy()            # 树模型用原始尺度，不需要 scaler
        if self.scaler is not None:
            X = scale_matrix(X, self.scaler)
        else:
            X = np.clip(X, -5.0, 5.0).astype(np.float32)

        res = self.predictor.predict(X)
        result: dict[str, object] = {
            "market": market,
            "code": code,
            "symbol": f"{market}{code}",
            "horizon_days": horizon,
            "prob_up": res["prob_up"],
            "signal": res["signal"],
            "model": res["model"],
            "kline_count": len(rows),
            "source": source,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            # 血缘透出：让前端/日志能回答"这次预测是哪一版模型、什么窗口"
            "model_version": meta.get("model_version"),
            "model_created_at": meta.get("created_at"),
            "feature_window": window,
        }
        if "note" in res:
            result["note"] = res["note"]

        # 风险预警（可选）：方向预测无 edge，风险判别才是已验证可用的信号
        if self.risk_predictor is not None:
            try:
                risk = self.risk_predictor.predict_risk(raw_X)
                result.update(risk)
                # 业务闭环：风险分 → 仓位建议（证据强度写进返回体，不藏着）
                result.update(position_advice(
                    float(risk["risk_prob"]), int(risk["risk_level"]),
                    base_pct=base_pct,
                    horizon=int(risk.get("risk_horizon", 0)) or None,
                    thr=float(risk.get("risk_thr", 0)) or None,
                ))
            except Exception as exc:  # noqa: BLE001
                logger.warning("风险预警推理失败（忽略）：%s", exc)

        self._cache[f"{market}{code}"] = (time.time(), result)
        return result

    def last_prediction(self, market: str, code: str) -> dict[str, object] | None:
        key = f"{market}{code}"
        item = self._cache.get(key)
        if item is None:
            return None
        ts, result = item
        if time.time() - ts > _CACHE_TTL_SECS:
            return None
        return result
