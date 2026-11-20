"""纯 numpy 知识蒸馏训练 + ONNX 导出（不依赖 torch）。

为什么有这个脚本
----------------
- ``train.py`` 走 PyTorch，做 Transformer→TCN 的「真·蒸馏」，但 torch 体积大、装起来慢。
- 本脚本只用 numpy + onnx，在任意装了 numpy 的环境（含本机）即可跑通一整套
  **训练 → 蒸馏 → 导出 ONNX → 被 quant-desk 推理链加载** 的流程，便于快速验证
  「蒸馏模型能进生产推理」这条链路。生产环境仍建议用 ``train.py`` 的 torch 版本拿更高精度。

蒸馏做法
--------
- Teacher：较宽的两层 MLP（64→32），只在硬标签（涨跌）上充分训练到收敛。
- Student：更窄的两层 MLP（16→8），同时学两样：
    * 硬标签 BCE（真实未来涨跌）
    * 软标签 KL（Teacher 输出的温度化概率分布，携带类别相似度信息）
  Loss = α·BCE + (1-α)·KD，T=4，α=0.7。
- 导出 Student 为 ONNX：输入 (None,30,11) → Flatten(330) → 两层 Gemm+ReLU → 输出 logit(None,1)。
  与 ``inference.ONNXPredictor`` 的输入/输出契约完全对齐（推理端再做 sigmoid）。

产出
----
- ``~/.quant-desk/ai_model.onnx``
- ``~/.quant-desk/ai_model.scaler.json``
重启后端后 ``POST /api/ai/predict`` 的 ``model`` 字段会从 ``rule_based`` 变为 ``onnx``。
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import urllib.request
from pathlib import Path

import numpy as np

# 让脚本可直接 import quant_desk 包
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from quant_desk.ai.features import (  # noqa: E402
    N_FEATURES,
    build_dataset,
    save_scaler,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("train_numpy_distill")

WINDOW = 30
HORIZON = 5
NIN = WINDOW * N_FEATURES  # 330


# --------------------------------------------------------------------------- #
# 轻量 numpy MLP（两层隐藏，ReLU），手写前向/反向，足够蒸馏演示              #
# --------------------------------------------------------------------------- #
def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))


def _sigmoid_d(z: np.ndarray) -> np.ndarray:
    s = _sigmoid(z)
    return s * (1.0 - s)


def _relu(z: np.ndarray) -> np.ndarray:
    return np.maximum(0.0, z)


def _relu_d(z: np.ndarray) -> np.ndarray:
    return (z > 0).astype(float)


class MLP2:
    """两层隐藏 MLP：logit = W3@relu(W2@relu(W1@x+b1)+b2)+b3。"""

    def __init__(self, h1: int, h2: int, nin: int = NIN, lr: float = 0.02) -> None:
        self.lr = lr
        rng = np.random.default_rng(42)
        self.W1 = rng.standard_normal((nin, h1)) * np.sqrt(2.0 / nin)
        self.b1 = np.zeros(h1)
        self.W2 = rng.standard_normal((h1, h2)) * np.sqrt(2.0 / h1)
        self.b2 = np.zeros(h2)
        self.W3 = rng.standard_normal((h2, 1)) * np.sqrt(2.0 / h2)
        self.b3 = np.zeros(1)

    def forward(self, x: np.ndarray) -> np.ndarray:
        self.x = x
        self.z1 = x @ self.W1 + self.b1
        self.a1 = _relu(self.z1)
        self.z2 = self.a1 @ self.W2 + self.b2
        self.a2 = _relu(self.z2)
        self.z3 = self.a2 @ self.W3 + self.b3
        return self.z3

    def backward(self, dz3: np.ndarray) -> None:
        dW3 = self.a2.T @ dz3
        db3 = dz3.sum(0)
        da2 = dz3 @ self.W3.T
        dz2 = da2 * _relu_d(self.z2)
        dW2 = self.a1.T @ dz2
        db2 = dz2.sum(0)
        da1 = dz2 @ self.W2.T
        dz1 = da1 * _relu_d(self.z1)
        dW1 = self.x.T @ dz1
        db1 = dz1.sum(0)
        self.W3 -= self.lr * dW3
        self.b3 -= self.lr * db3
        self.W2 -= self.lr * dW2
        self.b2 -= self.lr * db2
        self.W1 -= self.lr * dW1
        self.b1 -= self.lr * db1


def _batch_indices(n: int, bs: int, rng: np.random.Generator) -> list[np.ndarray]:
    perm = rng.permutation(n)
    return [perm[i : i + bs] for i in range(0, n, bs)]


def train_teacher(X: np.ndarray, y: np.ndarray, h1: int, h2: int,
                  epochs: int = 400, bs: int = 64, lr: float = 0.02) -> MLP2:
    """只在硬标签上训练 Teacher（BCE）。"""
    m = MLP2(h1, h2, lr=lr)
    n = len(X)
    rng = np.random.default_rng(7)
    yc = y.reshape(-1, 1).astype(np.float64)
    for _ in range(epochs):
        for idx in _batch_indices(n, bs, rng):
            logit = m.forward(X[idx])
            prob = _sigmoid(logit)
            dz = prob - yc[idx]          # d BCE / d logit
            m.backward(dz)
    return m


def train_student(X: np.ndarray, y: np.ndarray, teacher_logits: np.ndarray,
                 h1: int, h2: int, *, alpha: float = 0.7, T: float = 4.0,
                 epochs: int = 500, bs: int = 64, lr: float = 0.02) -> MLP2:
    """Student：硬标签 BCE + 软标签 KD（温度化 KL 近似为 soft-MSE）。"""
    m = MLP2(h1, h2, lr=lr)
    n = len(X)
    rng = np.random.default_rng(11)
    yc = y.reshape(-1, 1).astype(np.float64)
    t_soft = _sigmoid(teacher_logits / T)
    for _ in range(epochs):
        for idx in _batch_indices(n, bs, rng):
            logit = m.forward(X[idx])
            prob = _sigmoid(logit)
            # 硬标签梯度
            dz_hard = prob - yc[idx]
            # 软标签梯度（温度化）
            s_soft = _sigmoid(logit / T)
            dz_soft = (s_soft - t_soft[idx]) * _sigmoid_d(logit / T) / T
            dz = alpha * dz_hard + (1.0 - alpha) * dz_soft
            m.backward(dz)
    return m


def accuracy(model: MLP2, X: np.ndarray, y: np.ndarray) -> float:
    prob = _sigmoid(model.forward(X))
    pred = (prob > 0.5).astype(int).reshape(-1)
    return float((pred == y.reshape(-1)).mean())


# --------------------------------------------------------------------------- #
# 数据：默认合成动量数据（确定性，便于复现）；真实数据用 --symbol 拉         #
# --------------------------------------------------------------------------- #
def synthetic_ohlcv(n: int = 1200, seed: int = 2026) -> list[dict]:
    """造一段带牛/熊 regime 持续漂移的日线。

    regime 以 20~60 天为块在 +1/-1 间切换，块内每天带固定方向漂移；
    因此「当前处于牛/熊」可由近期 ma_dev / ret5 等特征判出，而未来 N 日涨跌
    与当前 regime 强相关——模型可学到 >0.5 的真实结构，而非拟合噪声。
    """
    rng = np.random.default_rng(seed)
    ret = np.zeros(n)
    i = 0
    while i < n:
        block = int(rng.integers(20, 60))
        drift = rng.choice([-1.0, 1.0]) * 0.0035   # 块内日漂移
        for _ in range(block):
            if i >= n:
                break
            ret[i] = drift + rng.standard_normal() * 0.01
            i += 1
    close = 10.0 * np.cumprod(1.0 + ret)
    out = []
    for i in range(n):
        c = float(close[i])
        o = float(close[i - 1]) if i > 0 else c
        h = max(o, c) * (1 + abs(rng.standard_normal()) * 0.01)
        l = min(o, c) * (1 - abs(rng.standard_normal()) * 0.01)
        v = float(1e6 * (1 + abs(rng.standard_normal())))
        out.append({"open": o, "high": h, "low": l, "close": c, "volume": v})
    return out


def fetch_real_klines(symbol: str, count: int, backend: str) -> tuple[list[dict], str]:
    """从运行中的 quant-desk 后端拉真实日线（复用 FQGate 同花顺网关）。

    返回 ``(rows, source)``。后端不可达或返回空时抛异常，由调用方回退合成数据。
    """
    m = re.match(r"^([A-Za-z]+)(\d+)$", symbol.strip())
    if m:
        market, code = m.group(1).upper(), m.group(2)
    else:
        market, code = "USHA", symbol.strip()
    body = json.dumps(
        {"market": market, "code": code, "count": count, "interval": "day", "adjust": "forward"}
    ).encode("utf-8")
    req = urllib.request.Request(
        backend.rstrip("/") + "/api/market/klines",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    rows = data.get("klines") or []
    source = data.get("source", "unknown")
    if not rows:
        raise RuntimeError(f"后端返回空 K 线（source={source}）")
    return rows, source


def build_training_set(rows: list[dict]):
    ds = build_dataset(rows, window=WINDOW, horizon=HORIZON, min_samples=50)
    if ds is None:
        raise RuntimeError("样本不足，无法构建训练集（请提供更多/更长的 K 线）")
    X, y, scaler = ds
    Xs = ((X - scaler["mean"]) / scaler["std"]).astype(np.float32)
    Xf = Xs.reshape(Xs.shape[0], -1)          # (n, 330)
    return Xf, y, scaler


def export_onnx(student: MLP2, h1: int, h2: int, path: Path) -> None:
    import onnx
    from onnx import TensorProto, helper, numpy_helper

    W1 = student.W1.astype(np.float32)
    b1 = student.b1.astype(np.float32)
    W2 = student.W2.astype(np.float32)
    b2 = student.b2.astype(np.float32)
    W3 = student.W3.astype(np.float32)
    b3 = student.b3.astype(np.float32)

    inits = [
        numpy_helper.from_array(W1, "W1"),
        numpy_helper.from_array(b1, "b1"),
        numpy_helper.from_array(W2, "W2"),
        numpy_helper.from_array(b2, "b2"),
        numpy_helper.from_array(W3, "W3"),
        numpy_helper.from_array(b3, "b3"),
        numpy_helper.from_array(np.array([-1, NIN], dtype=np.int64), "shape_flat"),
    ]
    nodes = [
        helper.make_node("Reshape", ["input", "shape_flat"], ["flat"]),
        helper.make_node("Gemm", ["flat", "W1", "b1"], ["h1"], alpha=1.0, beta=1.0),
        helper.make_node("Relu", ["h1"], ["a1"]),
        helper.make_node("Gemm", ["a1", "W2", "b2"], ["h2"], alpha=1.0, beta=1.0),
        helper.make_node("Relu", ["h2"], ["a2"]),
        helper.make_node("Gemm", ["a2", "W3", "b3"], ["output"], alpha=1.0, beta=1.0),
    ]
    graph = helper.make_graph(
        nodes, "distill_student",
        [helper.make_tensor_value_info("input", TensorProto.FLOAT, ["B", WINDOW, N_FEATURES])],
        [helper.make_tensor_value_info("output", TensorProto.FLOAT, ["B", 1])],
        inits,
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 13)])
    model.ir_version = 8
    onnx.checker.check_model(model)
    onnx.save(model, str(path))
    logger.info("ONNX 已导出：%s", path)


def main() -> None:
    ap = argparse.ArgumentParser(description="纯 numpy 知识蒸馏训练 + ONNX 导出")
    ap.add_argument("--symbol", default=None,
                    help="如 USHA600000：拉真实日线训练；不传则用合成数据演示")
    ap.add_argument("--count", type=int, default=1500, help="真实日线拉取根数（默认 1500）")
    ap.add_argument("--backend", default="http://127.0.0.1:18788", help="quant-desk 后端地址")
    ap.add_argument("--epochs", type=int, default=600, help="Teacher/Student 训练轮数")
    ap.add_argument("--out", default=None, help="ONNX 输出路径（默认 ~/.quant-desk/ai_model.onnx）")
    args = ap.parse_args()

    # 1) 数据：--symbol 优先拉真实行情，失败回退合成
    data_mode = "synthetic"
    if args.symbol:
        try:
            rows, source = fetch_real_klines(args.symbol, args.count, args.backend)
            logger.info("真实行情 %s：%d 根日线，来源=%s", args.symbol, len(rows), source)
            data_mode = "real"
        except Exception as exc:  # noqa: BLE001
            logger.warning("拉取真实行情失败（%s），回退合成数据", exc)
            rows = synthetic_ohlcv()
    else:
        rows = synthetic_ohlcv()

    Xf, y, scaler = build_training_set(rows)
    n = len(Xf)
    cut = int(n * 0.8)
    X_tr, X_te = Xf[:cut], Xf[cut:]
    y_tr, y_te = y[:cut], y[cut:]
    logger.info("样本 %d（训练 %d / 测试 %d），特征维度 %d，数据=%s",
                n, cut, n - cut, NIN, data_mode)

    # 2) Teacher
    teacher = train_teacher(X_tr, y_tr, h1=64, h2=32, epochs=args.epochs, lr=0.01)
    t_logits = teacher.forward(Xf)
    logger.info("Teacher  acc  train=%.3f test=%.3f",
                accuracy(teacher, X_tr, y_tr), accuracy(teacher, X_te, y_te))

    # 3) Student（蒸馏）
    student = train_student(X_tr, y_tr, t_logits, h1=16, h2=8, alpha=0.7, T=4.0,
                            epochs=args.epochs, lr=0.01)
    s_acc_tr = accuracy(student, X_tr, y_tr)
    s_acc_te = accuracy(student, X_te, y_te)
    logger.info("Student  acc  train=%.3f test=%.3f  (Teacher test=%.3f)",
                s_acc_tr, s_acc_te, accuracy(teacher, X_te, y_te))
    if data_mode == "real" and s_acc_te < 0.52:
        logger.warning("真实数据测试准确率 %.3f 接近随机——实盘日线涨跌本就弱势可预测，"
                       "此模型仅作流程验证，不可作投资依据。", s_acc_te)

    # 4) 导出
    out_dir = Path.home() / ".quant-desk"
    out_dir.mkdir(parents=True, exist_ok=True)
    onnx_path = Path(args.out) if args.out else (out_dir / "ai_model.onnx")
    scaler_path = onnx_path.with_suffix(".scaler.json")
    export_onnx(student, h1=16, h2=8, path=onnx_path)
    save_scaler(scaler, scaler_path)
    logger.info("scaler 已导出：%s", scaler_path)
    logger.info("完成（数据=%s）。重启 quant-desk 后端后，POST /api/ai/predict 的 model 字段变为 onnx。",
                data_mode)


if __name__ == "__main__":
    main()
