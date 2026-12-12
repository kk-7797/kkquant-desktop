"""quant_desk.ai.train 测试 —— 离线训练 + 知识蒸馏 + ONNX 导出整条 pipeline。

依赖 torch（ai extra），缺失时整文件跳过。
- 合成数据生成器契约
- 进程内 mini pipeline：Teacher 训练 → Student 蒸馏 → ONNX 导出 → 推理一致性
- CLI 端到端：``python -m quant_desk.ai.train`` 真实跑通并产出模型与 scaler
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from quant_desk.ai import train as train_mod
from quant_desk.ai.features import N_FEATURES, build_dataset, load_scaler
from quant_desk.ai.inference import ONNXPredictor, predict_from_rows

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _mini_pipeline(rows, tmp_path, *, window=20, horizon=3, epochs=2):
    out = tmp_path / "ai_model.onnx"
    ds = build_dataset(rows, window=window, horizon=horizon, min_samples=100)
    assert ds is not None
    X, y, scaler = ds
    n = len(X)
    split = int(n * 0.8)
    X_train, y_train = X[:split], y[:split]
    X_test, y_test = X[split:], y[split:]

    teacher = train_mod._train_teacher(X_train, y_train, window, epochs, 1e-3)
    student = train_mod._train_student(
        teacher, X_train, y_train, window, epochs, 1e-3, 0.7, 4.0
    )

    student.eval()
    dummy = torch.randn(1, window, N_FEATURES)
    # 与 train.py 保持一致：opset 18 + dynamic_shapes（dynamo 导出器下限/弃用项）
    batch_dim = torch.export.Dim("batch", min=1, max=None)
    torch.onnx.export(
        student,
        dummy,
        str(out),
        input_names=["input"],
        output_names=["logit"],
        dynamic_shapes={"x": {0: batch_dim}},
        opset_version=18,
    )
    train_mod.save_scaler(scaler, out.with_suffix(".scaler.json"))
    return out, scaler, student, teacher, X_test, y_test


def test_make_synthetic_rows_contract() -> None:
    rows = train_mod.make_synthetic_rows(n=200)
    assert len(rows) == 200
    assert {"date", "open", "high", "low", "close", "volume", "amount"} <= set(rows[0])


def test_pipeline_exports_onnx_and_scaler(tmp_path: Path) -> None:
    out, scaler, *_ = _mini_pipeline(train_mod.make_synthetic_rows(n=400, seed=1), tmp_path)
    assert out.exists()
    assert out.with_suffix(".scaler.json").exists()
    loaded = load_scaler(out.with_suffix(".scaler.json"))
    assert loaded is not None
    assert np.allclose(loaded["mean"], scaler["mean"])


def test_student_smaller_than_teacher_params(tmp_path: Path) -> None:
    _, _, student, teacher, _, _ = _mini_pipeline(
        train_mod.make_synthetic_rows(n=400, seed=2), tmp_path
    )
    pt = sum(p.numel() for p in teacher.parameters())
    ps = sum(p.numel() for p in student.parameters())
    assert ps < pt


def test_onnx_inference_matches_torch(tmp_path: Path) -> None:
    out, _, student, _, _, _ = _mini_pipeline(
        train_mod.make_synthetic_rows(n=400, seed=3), tmp_path
    )
    import onnxruntime as ort

    sess = ort.InferenceSession(str(out), providers=["CPUExecutionProvider"])
    in_name = sess.get_inputs()[0].name
    x = torch.randn(1, 20, N_FEATURES)
    onnx_out = sess.run(None, {in_name: x.numpy().astype("float32")})[0]
    with torch.no_grad():
        torch_out = student(x).numpy()
    assert np.allclose(onnx_out, torch_out, atol=1e-3)


def test_predict_from_rows_with_onnx(tmp_path: Path) -> None:
    out, scaler, _, _, _, _ = _mini_pipeline(
        train_mod.make_synthetic_rows(n=400, seed=4), tmp_path
    )
    rows = train_mod.make_synthetic_rows(n=120, seed=9)
    predictor = ONNXPredictor(str(out))
    res = predict_from_rows(rows, predictor, window=20, scaler=scaler)
    assert {"prob_up", "signal", "model"} <= set(res)
    assert res["model"] == "onnx"


def test_cli_runs_end_to_end(tmp_path: Path) -> None:
    out = tmp_path / "ai_model.onnx"
    env = dict(os.environ)
    env["QD_AI_MODEL"] = str(out)
    env["PYTHONPATH"] = "src" + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONIOENCODING"] = "utf-8"

    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "quant_desk.ai.train",
            "--epochs",
            "2",
            "--window",
            "20",
            "--horizon",
            "3",
        ],
        cwd=str(PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    assert proc.returncode == 0, proc.stderr
    assert out.exists(), "CLI 未产出 ONNX 模型"
    assert out.with_suffix(".scaler.json").exists(), "CLI 未产出 scaler"

    # 末段应打印含 teacher_acc / student_acc 的 JSON
    # 注意：torch 2.x 的 dynamo 导出器会把 [torch.onnx] 进度行打到 stdout，
    # 且 json.dumps(indent=2) 为多行，因此截取首个 '{' 到末尾 '}' 整体解析。
    text = proc.stdout
    start = text.index("{")
    end = text.rindex("}") + 1
    summary = json.loads(text[start:end])
    assert "teacher_acc" in summary and "student_acc" in summary
    assert summary["params_student"] < summary["params_teacher"]
