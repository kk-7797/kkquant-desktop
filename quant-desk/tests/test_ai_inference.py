"""quant_desk.ai.inference 测试。

- 规则基线（RuleBasedPredictor / load_predictor 降级）不依赖 torch / onnxruntime 之外的重型依赖。
- ONNX 推理往返测试需要 torch 来导出模型，用 pytest.importorskip 守卫，
  缺失 ai extra 时自动跳过，不影响最小环境。
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from quant_desk.ai.features import N_FEATURES, latest_window
from quant_desk.ai.inference import (
    ONNXPredictor,
    RuleBasedPredictor,
    load_predictor,
    predict_from_rows,
)


def _rows(n: int = 40, drift: float = 0.0) -> list[dict]:
    rows: list[dict] = []
    price = 10.0
    for i in range(n):
        price *= 1.0 + drift + np.random.normal(0, 0.001)
        rows.append(
            {
                "date": str(20200101 + i),
                "open": price,
                "high": price * 1.002,
                "low": price * 0.998,
                "close": price,
                "volume": 1e5,
            }
        )
    return rows


def test_rule_based_predict_structure() -> None:
    X = latest_window(_rows(40), window=30)
    pred = RuleBasedPredictor().predict(X)
    assert {"prob_up", "signal", "model", "note"} <= set(pred)
    assert 0.0 <= pred["prob_up"] <= 1.0
    assert pred["signal"] in {"buy", "sell", "hold"}
    assert pred["model"] == "rule_based"


def test_load_predictor_falls_back_when_missing() -> None:
    assert load_predictor(None).name == "rule_based"
    assert load_predictor("/no/such/file.onnx").name == "rule_based"


def test_predict_from_rows_rule_based() -> None:
    pred = predict_from_rows(_rows(40, drift=0.002), RuleBasedPredictor(), window=30)
    assert "prob_up" in pred and "signal" in pred


def test_onnx_predictor_round_trip(tmp_path: Path) -> None:
    torch = pytest.importorskip("torch")
    from quant_desk.ai.models import TCNStudent

    out = tmp_path / "m.onnx"
    model = TCNStudent(N_FEATURES)
    model.eval()
    dummy = torch.randn(1, 30, N_FEATURES)
    # 与 train.py 保持一致：opset 18 + dynamic_shapes（dynamo 导出器下限/弃用项）
    batch_dim = torch.export.Dim("batch", min=1, max=None)
    torch.onnx.export(
        model,
        dummy,
        str(out),
        input_names=["input"],
        output_names=["logit"],
        dynamic_shapes={"x": {0: batch_dim}},
        opset_version=18,
    )

    pred = ONNXPredictor(str(out)).predict(dummy.numpy().astype("float32"))
    assert {"prob_up", "signal", "model"} <= set(pred)
    assert pred["model"] == "onnx"

    # 导出前后数值一致
    with torch.no_grad():
        torch_logit = float(model(dummy).reshape(-1)[0])
    prob_torch = 1.0 / (1.0 + np.exp(-torch_logit))
    assert abs(pred["prob_up"] - prob_torch) < 1e-3
