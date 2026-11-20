"""quant_desk.ai —— 量化 AI 训练 / 蒸馏 / 推理模块。

分层
----
- 推理运行时（本包导入，app 启动即用）：``service.AIEngine``、``features``、
  ``inference``，仅依赖 numpy + 可选 onnxruntime。
- 训练离线（独立脚本，不在 app 导入）：``models``、``train``，依赖 torch。
  通过 ``python -m quant_desk.ai.train`` 或 ``scripts/collect_and_train.py`` 调用。

预测任务默认「未来 horizon 日涨跌分类」（涨=1 / 跌=0），蒸馏把大模型 Teacher
（Transformer/TFT）压缩成小模型 Student（TCN/LSTM）做 CPU 实时推理。
"""
from __future__ import annotations

from .features import (
    FEATURE_NAMES,
    N_FEATURES,
    build_dataset,
    latest_window,
    load_scaler,
    save_scaler,
    scale_matrix,
)
from .inference import (
    ONNXPredictor,
    Predictor,
    RuleBasedPredictor,
    load_predictor,
    predict_from_rows,
)
from .service import AIEngine

__all__ = [
    "AIEngine",
    "FEATURE_NAMES",
    "N_FEATURES",
    "build_dataset",
    "latest_window",
    "load_scaler",
    "save_scaler",
    "scale_matrix",
    "ONNXPredictor",
    "Predictor",
    "RuleBasedPredictor",
    "load_predictor",
    "predict_from_rows",
]
