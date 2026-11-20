"""离线训练 + 知识蒸馏 + ONNX 导出。

用法
----
    # 无行情环境也能跑通：用合成动量数据验证整条 pipeline
    python -m quant_desk.ai.train

    # 拉真实日线训练（需 FQGate 在线）
    python -m quant_desk.ai.train --symbol USHA600000 --epochs 40

产物
----
- ``ai_model.onnx``：蒸馏后的 Student（TCN），供 onnxruntime 实时推理
- ``ai_model.scaler.json``：训练集特征均值/标准差，推理时复用保证口径一致

注意：合成数据训练的模型仅供「验证 pipeline 跑通」，不要用于真金白银决策。
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import os
from datetime import datetime
from pathlib import Path

import numpy as np

from .features import N_FEATURES, build_dataset, save_scaler
from .models import TCNStudent, TransformerTeacher, distillation_loss

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _now_version() -> str:
    """默认版本号：训练时刻（秒级），便于"这版模型是什么时候训出来的"一眼可读。"""
    return datetime.now().strftime("v%Y%m%dT%H%M%S")


def _sha256(path: Path) -> str | None:
    """产物指纹：用于判断磁盘上的 onnx 与元数据是否还是同一版。"""
    try:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:  # noqa: BLE001 - 指纹算不出来不该阻断导出
        return None


# --------------------------------------------------------------------------- #
# 数据                                                                         #
# --------------------------------------------------------------------------- #

def make_synthetic_rows(n: int = 1500, seed: int = 0) -> list[dict]:
    """生成带「动量 regime」的伪 OHLCV，使模型能从动量特征学到 >50% 准确率。"""
    rng = np.random.default_rng(seed)
    trend = np.zeros(n)
    cur = 0.0
    for i in range(n):
        if rng.random() < 0.02:  # 切换趋势方向
            cur = rng.choice([-1, 1]) * rng.uniform(0.0008, 0.003)
        trend[i] = cur
    ret = trend + rng.normal(0, 0.01, n)
    close = 10.0 * np.cumprod(1.0 + ret)
    open_ = np.concatenate([[close[0]], close[:-1]])
    high = np.maximum(close, open_) * (1 + np.abs(rng.normal(0, 0.005, n)))
    low = np.minimum(close, open_) * (1 - np.abs(rng.normal(0, 0.005, n)))
    vol = rng.integers(int(1e5), int(1e6), n).astype(float)
    rows: list[dict] = []
    for i in range(n):
        day = 20200101 + i  # 仅占位，特征计算不依赖真实日历
        rows.append({
            "date": str(day),
            "open": round(float(open_[i]), 3),
            "high": round(float(high[i]), 3),
            "low": round(float(low[i]), 3),
            "close": round(float(close[i]), 3),
            "volume": float(vol[i]),
            "amount": float(vol[i]) * float(close[i]),
        })
    return rows


async def fetch_real_rows(symbol: str, count: int = 2000) -> list[dict] | None:
    """若 FQGate 在线则拉真实日线；否则返回 None。"""
    try:
        from ..clients.fqgate import FQGateClient

        client = FQGateClient()
        market, code = symbol[:4], symbol[4:]
        data = await client.klines(market, code, count=count, interval="day")
        await client.aclose()
        return data if isinstance(data, list) and data else None
    except Exception as exc:  # noqa: BLE001
        logger.warning("拉取真实行情失败，将使用合成数据：%s", exc)
        return None


# --------------------------------------------------------------------------- #
# 训练工具                                                                     #
# --------------------------------------------------------------------------- #

def _to_loader(X, y, batch_size, shuffle):
    import torch
    from torch.utils.data import DataLoader, TensorDataset

    ds = TensorDataset(torch.from_numpy(X), torch.from_numpy(y))
    return DataLoader(ds, batch_size=batch_size, shuffle=shuffle)


def _accuracy(logits, y):
    import torch

    pred = (torch.sigmoid(logits) > 0.5).long()
    return (pred == y).float().mean().item()


def _train_teacher(X_train, y_train, window, epochs, lr, batch=64):
    import torch

    torch.manual_seed(0)
    model = TransformerTeacher(N_FEATURES)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    loss_fn = torch.nn.functional.binary_cross_entropy_with_logits
    loader = _to_loader(X_train, y_train, batch, True)
    model.train()
    for ep in range(epochs):
        for xb, yb in loader:
            opt.zero_grad()
            loss = loss_fn(model(xb), yb.float().unsqueeze(1))
            loss.backward()
            opt.step()
    return model


def _train_student(teacher, X_train, y_train, window, epochs, lr, alpha, T, batch=64):
    import torch

    torch.manual_seed(0)
    student = TCNStudent(N_FEATURES)
    opt = torch.optim.Adam(student.parameters(), lr=lr)
    teacher.eval()
    loader = _to_loader(X_train, y_train, batch, True)
    student.train()
    for ep in range(epochs):
        for xb, yb in loader:
            opt.zero_grad()
            with torch.no_grad():
                t_logits = teacher(xb)
            s_logits = student(xb)
            loss = distillation_loss(s_logits, t_logits, yb, T=T, alpha=alpha)
            loss.backward()
            opt.step()
    return student


# --------------------------------------------------------------------------- #
# Walk-forward（torch 版样本外评估）                                          #
# --------------------------------------------------------------------------- #
def _walkforward_torch(rows, window, horizon, *, train_samples=640, hold_samples=64,
                      epochs=20, lr=1e-3, alpha=0.7, T=4.0):
    """训练集全量滑窗样本已按时间排序，逐折只用过去样本训练、预测未来样本。

    返回逐折样本外准确率列表。需要 torch（本函数体内导入，避免影响无 torch 环境）。
    """
    import torch  # noqa: F401

    ds = build_dataset(rows, window=window, horizon=horizon, min_samples=train_samples + hold_samples + 50)
    if ds is None:
        raise SystemExit("数据样本不足，无法 walk-forward")
    X, y, _scaler = ds
    Xs = ((X - _scaler["mean"]) / _scaler["std"]).astype(np.float32)
    n = len(Xs)
    oos_acc = []
    fold = 0
    start = 0
    while start + train_samples + hold_samples <= n:
        te_end = start + train_samples + hold_samples
        Xtr, ytr = Xs[start:start + train_samples], y[start:start + train_samples]
        Xte, yte = Xs[start + train_samples:te_end], y[start + train_samples:te_end]
        teacher = _train_teacher(Xtr, ytr, window, epochs, lr)
        t_logits = teacher(torch.from_numpy(Xtr))
        student = _train_student(teacher, Xtr, ytr, window, epochs, lr, alpha, T)
        acc = _accuracy(student(torch.from_numpy(Xte)), torch.from_numpy(yte))
        oos_acc.append(float(acc))
        logger.info("第 %d 折：样本[%d,%d)训练 / [%d,%d)预测  OOS acc=%.3f",
                    fold + 1, start, start + train_samples, start + train_samples, te_end, acc)
        fold += 1
        start += hold_samples
    return oos_acc


# --------------------------------------------------------------------------- #
# 主流程                                                                       #
# --------------------------------------------------------------------------- #

def run_training(
    rows: list[dict],
    *,
    window: int = 30,
    horizon: int = 5,
    epochs: int = 30,
    lr: float = 1e-3,
    alpha: float = 0.7,
    temperature: float = 4.0,
    out: str | Path,
    min_samples: int = 100,
) -> dict:
    """Teacher 训练 → Student 蒸馏 → ONNX 导出 → onnxruntime 自检。

    CLI（``main``）与 ModelTrainingJob worker 共用本实现，保证两条入口行为一致。
    ``rows`` 为 OHLCV 字典列表（date/open/high/low/close/volume/amount）。
    返回摘要 dict（teacher_acc/student_acc/model/window/horizon/params_*）。
    样本不足抛 ``ValueError``；由调用方决定转为 SystemExit 或任务失败回调。
    """
    import torch  # 训练依赖 torch；延迟导入，避免 import 本模块即拖入 torch

    ds = build_dataset(rows, window=window, horizon=horizon, min_samples=min_samples)
    if ds is None:
        raise ValueError("数据样本不足，无法训练")
    X, y, scaler = ds
    n = len(X)
    split = int(n * 0.8)
    X_train, y_train = X[:split], y[:split]
    X_test, y_test = X[split:], y[split:]

    logger.info("训练 Teacher（Transformer）…")
    teacher = _train_teacher(X_train, y_train, window, epochs, lr)
    teacher.eval()
    with torch.no_grad():
        t_acc = _accuracy(teacher(torch.from_numpy(X_test)), torch.from_numpy(y_test))
    logger.info("Teacher 测试准确率 = %.3f", t_acc)

    logger.info("蒸馏 Student（TCN）…")
    student = _train_student(
        teacher, X_train, y_train, window, epochs, lr,
        alpha=alpha, T=temperature,
    )
    student.eval()
    with torch.no_grad():
        s_acc = _accuracy(student(torch.from_numpy(X_test)), torch.from_numpy(y_test))
    logger.info("Student 测试准确率 = %.3f（Teacher=%.3f）", s_acc, t_acc)

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    dummy = torch.randn(1, window, N_FEATURES)
    # opset 18：torch>=2.9 的 dynamo 导出器下限即 18——请求更低版本会触发
    # 「自动转版→onnxscript/ONNX C API 转换失败→保留 18」的噪音与 Traceback；
    # onnxruntime>=1.16 已支持 opset 18。dynamic_shapes 取代 dynamic_axes
    # （后者在 dynamo 导出路径已弃用，键为 forward 形参名 "x"）。
    batch_dim = torch.export.Dim("batch", min=1, max=None)
    torch.onnx.export(
        student, dummy, str(out),
        input_names=["input"], output_names=["logit"],
        dynamic_shapes={"x": {0: batch_dim}},
        opset_version=18,
    )
    save_scaler(scaler, out.with_suffix(".scaler.json"))
    # 血缘 sidecar：inference 会读同名 .meta.json，此前没有任何代码写它，
    # 导致 window/horizon 落回默认值、模型换了版本也查不出来。
    # 这里把「训练参数 + 数据集快照 + 指标 + 产物指纹」一次性落盘。
    meta = {
        "model_version": os.environ.get("QD_AI_MODEL_VERSION") or _now_version(),
        "created_at": _now_iso(),
        "artifact": str(out),
        "artifact_sha256": _sha256(out),
        "input_features": int(N_FEATURES),
        "window": int(window),
        "horizon": int(horizon),
        # inference 侧读 risk_horizon；两个键都写，避免旧调用方落回默认
        "risk_horizon": int(horizon),
        "dataset": {
            "rows": int(len(rows)),
            "samples": int(n),
            "train_samples": int(split),
            "test_samples": int(n - split),
            "first_date": str(rows[0].get("date")) if rows else None,
            "last_date": str(rows[-1].get("date")) if rows else None,
        },
        "metrics": {
            "teacher_acc": round(float(t_acc), 4),
            "student_acc": round(float(s_acc), 4),
        },
        "train_args": {
            "epochs": int(epochs),
            "lr": float(lr),
            "alpha": float(alpha),
            "temperature": float(temperature),
        },
        "params": {
            "teacher": int(sum(p.numel() for p in teacher.parameters())),
            "student": int(sum(p.numel() for p in student.parameters())),
        },
    }
    try:
        out.with_suffix(".meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("已导出血缘元数据：%s", out.with_suffix(".meta.json"))
    except Exception as exc:  # noqa: BLE001 - 元数据写失败不阻断模型产出
        logger.warning("元数据落盘失败（不影响模型）：%s", exc)
    logger.info("已导出：%s 与 %s", out, out.with_suffix(".scaler.json"))

    try:
        import onnxruntime as ort

        sess = ort.InferenceSession(str(out), providers=["CPUExecutionProvider"])
        in_name = sess.get_inputs()[0].name
        out_arr = sess.run(None, {in_name: dummy.numpy().astype("float32")})[0]
        prob = 1.0 / (1.0 + np.exp(-float(np.asarray(out_arr).reshape(-1)[0])))
        logger.info("ONNX 推理自检通过，示例 prob_up=%.3f", prob)
    except Exception as exc:  # noqa: BLE001
        logger.warning("onnxruntime 未安装或验证失败（不影响导出）：%s", exc)

    return {
        "teacher_acc": round(t_acc, 4),
        "student_acc": round(s_acc, 4),
        "model": str(out),
        "window": window,
        "horizon": horizon,
        "params_teacher": sum(p.numel() for p in teacher.parameters()),
        "params_student": sum(p.numel() for p in student.parameters()),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="量化 AI 训练 + 蒸馏 + 导出")
    ap.add_argument("--symbol", default=None, help="真实标的，如 USHA600000（需 FQGate 在线）")
    ap.add_argument("--window", type=int, default=30)
    ap.add_argument("--horizon", type=int, default=5)
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--alpha", type=float, default=0.7, help="蒸馏中硬标签损失权重")
    ap.add_argument("--temperature", type=float, default=4.0)
    ap.add_argument("--count", type=int, default=2500, help="真实日线拉取根数（更长历史）")
    ap.add_argument("--walk-forward", action="store_true",
                    help="改为 walk-forward 样本外评估（不导出模型，仅看 OOS 准确率）")
    ap.add_argument("--train-samples", type=int, default=640, help="每折训练样本数")
    ap.add_argument("--hold-samples", type=int, default=64, help="每折样本外预测样本数")
    ap.add_argument("--out", default=os.environ.get(
        "QD_AI_MODEL", str(Path.home() / ".quant-desk" / "ai_model.onnx")))
    args = ap.parse_args()
    import torch  # 训练脚本依赖 torch；必须在取数据前导入，供评估/蒸馏/导出全程使用

    # 1) 取数据
    rows: list[dict] | None = None
    if args.symbol:
        rows = asyncio.run(fetch_real_rows(args.symbol, count=args.count))
    if not rows:
        logger.info("使用合成动量数据（演示 pipeline）")
        rows = make_synthetic_rows(n=1500)

    # 2) 分发：walk-forward 样本外评估，或训练 + 蒸馏 + 导出
    if args.walk_forward:
        oos = _walkforward_torch(
            rows, args.window, args.horizon,
            train_samples=args.train_samples, hold_samples=args.hold_samples,
            epochs=args.epochs, lr=args.lr, alpha=args.alpha, T=args.temperature,
        )
        print(json.dumps({
            "mode": "walk-forward",
            "window": args.window,
            "horizon": args.horizon,
            "folds": len(oos),
            "oos_acc": [round(a, 4) for a in oos],
            "oos_mean": round(sum(oos) / len(oos), 4) if oos else None,
        }, ensure_ascii=False, indent=2))
        return

    try:
        summary = run_training(
            rows,
            window=args.window, horizon=args.horizon, epochs=args.epochs,
            lr=args.lr, alpha=args.alpha, temperature=args.temperature,
            out=args.out,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    main()
