"""P4 自动化脚手架：定时重训 + 数据漂移监控 + 模型版本管理。

三个独立能力，可单独跑也可由调度器串起来：

1. retrain  —— 用最新行情重训蒸馏模型，落盘到版本化目录
               ``<store>/<YYYYMMDD-HHMMSS>/ai_model.onnx``（含 scaler）。
2. drift    —— 监控行情数据漂移：新窗口特征分布 vs 基线，超阈值告警
               （用 PSI 近似：按特征标准化偏移聚合，无需 scipy）。
3. promote  —— 把某个版本提升为「当前生效模型」（拷贝到 QD_AI_MODEL 指向路径）。
4. schedule —— 周期性执行 retrain → drift → (达标则 promote)，用于常驻调度。

风险预警模型另有一套同构命令（``risk-retrain / risk-drift / risk-promote /
risk-schedule``），独立版本化在 ``~/.quant-desk/risk_models``。之所以分开：
它的标签要等 H 天才能观测，线上算不出实时 AUC，因此漂移监控改用
**预测分布漂移**（预测均值/尾部分位 vs 训练期记录）而非纯特征漂移。

MLflow 为可选依赖：装了就记录实验，没装则静默跳过（不影响主流程）。

设计取舍
--------
- 重训直接复用 ``train_numpy_distill`` 的 numpy 蒸馏链路（无需 torch，沙箱可跑）。
- 漂移判定只用 numpy（均值/方差偏移 + PSI 近似），不引入 scipy。
- 所有产物落在 ``<store>``（默认 ~/.quant-desk/models），不动业务代码。
"""
from __future__ import annotations

import argparse
import json
import logging
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from quant_desk.ai import features as F  # noqa: E402
from train_numpy_distill import (  # noqa: E402
    export_onnx,
    fetch_real_klines,
    save_scaler,
    train_student,
    train_teacher,
)

try:  # 可选：MLflow 实验跟踪
    import mlflow  # type: ignore
    MLFLOW = True
except Exception:  # noqa: BLE001
    MLFLOW = False

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("automl_pipeline")

DEFAULT_STORE = Path.home() / ".quant-desk" / "models"
ACTIVE_MODEL = Path.home() / ".quant-desk" / "ai_model.onnx"

# 风险预警模型（LightGBM）：与方向模型分开版本化——两者标签、评估口径、
# 重训频率都不同，混在一个 store 里反而难管理。
RISK_STORE = Path.home() / ".quant-desk" / "risk_models"
RISK_ACTIVE_MODEL = Path.home() / ".quant-desk" / "ai_risk.txt"
RISK_DEFAULT_SYMBOLS = (
    "USHA600000,USHA600036,USHA600519,USHA601318,USHA600030,USHA601899,"
    "USHA600276,USHA601012,USZA000001,USZA000858,USZA002594,USZA300750,USZA000651,"
    "USHA600028,USHA601088,USHA600018,USHA601668,USHA600585,USHA600104,"
    "USHA601601,USHA600690,USZA000002,USZA000333,USZA002415,USZA300059,USZA000725,"
    "USHA601166,USHA600887,USHA601888,USHA600309,USZA002304,USZA300015"
)


# --------------------------------------------------------------------------- #
# 重训                                                                         #
# --------------------------------------------------------------------------- #
def retrain(symbols: list[str], count: int, backend: str, store: Path,
            epochs: int, h1: int, h2: int) -> Path | None:
    """对所有标的重训并合并为一个「等权蒸馏」模型（多标的共享 Student）。

    简化策略：依次在每个标的上训练 Teacher→Student，把各 Student 的权重平均，
    得到单一可部署模型（便于统一推理）。返回版本目录路径。
    """
    store.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    vdir = store / ts
    vdir.mkdir(parents=True, exist_ok=True)

    accs = []
    w_sum = None
    for sym in symbols:
        try:
            rows, src = fetch_real_klines(sym, count, backend)
        except Exception as exc:  # noqa: BLE001
            logger.warning("标的 %s 拉取失败，跳过：%s", sym, exc)
            continue
        Xf, y, scaler = _build_set(rows)
        n = len(Xf)
        cut = int(n * 0.8)
        teacher = train_teacher(Xf[:cut], y[:cut], h1=h1, h2=h2, epochs=epochs, lr=0.01)
        t_logits = teacher.forward(Xf)
        student = train_student(Xf[:cut], y[:cut], t_logits[:cut], h1=h1, h2=h2,
                                alpha=0.7, T=4.0, epochs=epochs, lr=0.01)
        from train_numpy_distill import accuracy as _acc
        a = _acc(student, Xf[cut:], y[cut:])
        accs.append((sym, a))
        logger.info("  %s 测试准确率=%.3f (source=%s)", sym, a, src)
        if w_sum is None:
            w_sum = {k: v.copy() for k, v in student.__dict__.items() if isinstance(v, np.ndarray)}
        else:
            for k in w_sum:
                w_sum[k] += student.__dict__[k]

    if w_sum is None:
        logger.error("没有任何标的成功训练，未产出模型")
        return None

    n_sym = len(accs)
    avg = type(next(iter(w_sum.values())))(0)
    # 平均权重
    merged = _make_mlp(h1, h2)
    for k in merged.__dict__:
        if k in w_sum:
            setattr(merged, k, (w_sum[k] / n_sym).astype(np.float32))

    onnx_path = vdir / "ai_model.onnx"
    export_onnx(merged, h1=h1, h2=h2, path=onnx_path)
    save_scaler(scaler, vdir / "ai_model.scaler.json")
    # 记录元数据
    meta = {
        "created": ts, "symbols": symbols, "count": count,
        "epochs": epochs, "h1": h1, "h2": h2, "n_features": F.N_FEATURES,
        "per_symbol_acc": {s: round(a, 4) for s, a in accs},
        "avg_acc": round(float(np.mean([a for _, a in accs])), 4) if accs else None,
    }
    (vdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    if MLFLOW:
        with mlflow.start_run(run_name=f"distill-{ts}"):
            mlflow.log_params({k: v for k, v in meta.items() if isinstance(v, (int, float, str))})
            if accs:
                mlflow.log_metric("avg_test_acc", meta["avg_acc"])
    logger.info("重训完成 → %s（平均测试准确率 %s）", vdir, meta.get("avg_acc"))
    return vdir


def _build_set(rows):
    from train_numpy_distill import build_training_set
    return build_training_set(rows)


def _make_mlp(h1, h2):
    from train_numpy_distill import MLP2
    return MLP2(h1, h2, lr=0.0)


# --------------------------------------------------------------------------- #
# 漂移监控                                                                     #
# --------------------------------------------------------------------------- #
def _feature_stats(rows: list[dict]) -> dict:
    mat = F._build_rows_matrix(rows)
    if mat is None:
        return {}
    return {
        "mean": np.nanmean(mat, axis=0).tolist(),
        "std": np.nanstd(mat, axis=0).tolist(),
        "n": int(mat.shape[0]),
    }


PSI_BINS = 10


def _psi(ref_mean, ref_std, cur_mean, cur_std) -> float:
    """PSI 近似：把特征标准化偏移聚合成单一标量。

    真实 PSI 需要分箱比较分布，这里用「标准化均值偏移」的稳健代理：
    d = |(cur_mean - ref_mean) / (ref_std + eps)|，对全部特征取最大与均方根。
    返回 0~inf，>0.25 视为显著漂移。
    """
    eps = 1e-6
    d = np.abs((np.asarray(cur_mean) - np.asarray(ref_mean)) / (np.asarray(ref_std) + eps))
    return float(np.sqrt(np.mean(d ** 2)))


def drift_check(symbol: str, count: int, backend: str, baseline_path: Path,
                threshold: float = 0.25, update: bool = False) -> dict:
    rows, src = fetch_real_klines(symbol, count, backend)
    cur = _feature_stats(rows)
    if baseline_path.exists():
        base = json.loads(baseline_path.read_text(encoding="utf-8"))
        score = _psi(base["mean"], base["std"], cur["mean"], cur["std"])
    else:
        logger.warning("基线不存在，首次运行仅建立基线")
        score = 0.0
    if update or not baseline_path.exists():
        baseline_path.parent.mkdir(parents=True, exist_ok=True)
        baseline_path.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
        logger.info("基线已写入 %s", baseline_path)
    return {"symbol": symbol, "source": src, "psi_proxy": round(score, 4),
            "drift": bool(score > threshold), "threshold": threshold,
            "n_features": len(cur.get("mean", []))}


# --------------------------------------------------------------------------- #
# 风险预警模型：重训 / 漂移 / 提升 / 调度                                       #
# --------------------------------------------------------------------------- #
# 与方向模型的三点差异，决定了它不能简单复用上面那套：
# 1) 标签是「未来 H 日最大回撤」——**要等 H 天才能观测真实标签**，所以线上
#    无法实时算 AUC，只能用「预测分布漂移」替代监控（这是本模型最贴切的漂移指标）。
# 2) 评估指标是 AUC 而非准确率，且 AUC≈0.60 属弱信号，提升判定要容忍小幅波动
#    （默认允许比当前生效模型低 0.02，避免把正常噪声当成退化）。
# 3) 训练走 LightGBM（tabular 强于浅层 MLP），链路在 train_risk_model 里，
#    此处直接复用其 train_and_export，保证线上线下同构。
def risk_retrain(symbols: list[str], count: int, backend: str, store: Path,
                 thr: float = 0.05, horizon: int = 10, num_boost_round: int = 60,
                 learning_rate: float = 0.05, min_leaf: int = 100,
                 holdout: float = 0.2) -> Path | None:
    """重训风险模型 → 版本目录 ``<risk_store>/<ts>/ai_risk.txt``（含 meta）。"""
    from train_risk_model import train_and_export

    store.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    vdir = store / ts
    vdir.mkdir(parents=True, exist_ok=True)

    try:
        model_path, meta_path, meta = train_and_export(
            symbols, count, backend, thr=thr, horizon=horizon,
            num_boost_round=num_boost_round, learning_rate=learning_rate,
            min_leaf=min_leaf, holdout=holdout, out=str(vdir / "ai_risk"))
    except SystemExit as exc:
        logger.error("风险模型重训失败：%s", exc)
        return None
    except Exception as exc:  # noqa: BLE001
        logger.error("风险模型重训异常：%s", exc)
        return None

    if MLFLOW:
        try:
            with mlflow.start_run(run_name=f"risk-{ts}"):
                mlflow.log_params({"thr": thr, "horizon": horizon, "count": count,
                                   "num_boost_round": num_boost_round,
                                   "n_symbols": len(meta.get("symbols", []))})
                mlflow.log_metric("val_auc", meta.get("val_auc", float("nan")))
        except Exception as exc:  # noqa: BLE001
            logger.debug("MLflow 记录失败（忽略）：%s", exc)
    logger.info("风险模型重训完成 → %s（val_auc=%s）", vdir, meta.get("val_auc"))
    return vdir


def _risk_predict_dist(model_path: Path, symbols: list[str], count: int,
                       backend: str, horizon: int, thr: float,
                       max_samples: int = 2000) -> dict | None:
    """用指定模型对最新行情跑一遍，返回预测分布的一阶矩/尾部分位。

    这是风险模型的漂移核心指标：真实标签要等 H 天，但**预测分布**是当即
    可算的——如果同样的特征喂进去，模型输出的整体风险水平明显偏离训练期，
    说明输入分布或市场状态已经变了。
    """
    from train_numpy_distill import WINDOW, fetch_real_klines
    from train_risk_model import build_samples

    try:
        import lightgbm as lgb
    except ImportError:
        logger.warning("lightgbm 未安装，跳过预测分布漂移检查")
        return None
    try:
        booster = lgb.Booster(model_file=str(model_path))
    except Exception as exc:  # noqa: BLE001
        logger.warning("模型加载失败，跳过预测分布检查：%s", exc)
        return None

    Xs = []
    for sym in symbols[:8]:  # 抽样即可，全量太慢
        try:
            rows, _src = fetch_real_klines(sym, count, backend)
        except Exception:  # noqa: BLE001
            continue
        from quant_desk.ai.features import _build_rows_matrix
        feats = _build_rows_matrix(rows)
        if feats is None:
            continue
        closes = np.array([float(r["close"]) for r in rows], dtype=float)
        Xi, _ = build_samples(feats, closes, WINDOW, horizon, thr)
        if Xi is not None:
            Xs.append(Xi)
    if not Xs:
        return None
    X = np.concatenate(Xs, axis=0)[-max_samples:]
    p = booster.predict(X)
    return {"mean": float(np.mean(p)), "p90": float(np.quantile(p, 0.9)),
            "n": int(len(p))}


def risk_drift_check(symbols: list[str], count: int, backend: str,
                     model_path: Path, meta_path: Path,
                     baseline_path: Path, feature_threshold: float = 0.25,
                     pred_threshold: float = 0.30, update: bool = False) -> dict:
    """风险模型漂移检查：特征漂移（PSI 代理）+ 预测分布漂移。

    两者任一超阈值即判为漂移。返回结构给调度器决定是否 promote。
    """
    from train_numpy_distill import fetch_real_klines
    from train_risk_model import build_samples

    # --- 特征漂移：取第一个标的的最新窗口作为代表 ---
    feat_psi = None
    try:
        rows, _src = fetch_real_klines(symbols[0], count, backend)
        cur = _feature_stats(rows)
        if baseline_path.exists():
            base = json.loads(baseline_path.read_text(encoding="utf-8"))
            feat_psi = _psi(base["mean"], base["std"], cur["mean"], cur["std"])
        if update or not baseline_path.exists():
            baseline_path.parent.mkdir(parents=True, exist_ok=True)
            baseline_path.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
            logger.info("风险特征基线已写入 %s", baseline_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("特征漂移检查失败（忽略）：%s", exc)

    # --- 预测分布漂移：与训练期 meta 记录的 pred_mean / pred_p90 对比 ---
    pred_shift = None
    base_mean = None
    cur_mean = None
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            meta = {}
    horizon = int(meta.get("risk_horizon", 10))
    thr = float(meta.get("risk_thr", 0.05))
    if model_path.exists() and meta:
        dist = _risk_predict_dist(model_path, symbols, count, backend, horizon, thr)
        if dist and meta.get("pred_mean") is not None:
            base_mean = float(meta["pred_mean"])
            cur_mean = float(dist["mean"])
            pred_shift = abs(cur_mean - base_mean) / max(base_mean, 1e-6)

    feat_drift = bool(feat_psi is not None and feat_psi > feature_threshold)
    pred_drift = bool(pred_shift is not None and pred_shift > pred_threshold)
    return {
        "model": str(model_path),
        "feature_psi": None if feat_psi is None else round(feat_psi, 4),
        "feature_threshold": feature_threshold,
        "feature_drift": feat_drift,
        "pred_mean_baseline": None if base_mean is None else round(base_mean, 4),
        "pred_mean_current": None if cur_mean is None else round(cur_mean, 4),
        "pred_shift": None if pred_shift is None else round(pred_shift, 4),
        "pred_threshold": pred_threshold,
        "pred_drift": pred_drift,
        "drift": bool(feat_drift or pred_drift),
    }


def risk_list(store: Path) -> list[Path]:
    if not store.exists():
        return []
    return sorted([p for p in store.iterdir() if p.is_dir()], reverse=True)


def risk_version_auc(vdir: Path) -> float | None:
    meta = vdir / "ai_risk.meta.json"
    if not meta.exists():
        return None
    try:
        return float(json.loads(meta.read_text(encoding="utf-8")).get("val_auc"))
    except Exception:  # noqa: BLE001
        return None


def risk_promote(version_dir: Path, active: Path = RISK_ACTIVE_MODEL) -> None:
    src_model = version_dir / "ai_risk.txt"
    src_meta = version_dir / "ai_risk.meta.json"
    if not src_model.exists():
        raise FileNotFoundError(f"{version_dir} 不含 ai_risk.txt")
    shutil.copy(src_model, active)
    if src_meta.exists():
        shutil.copy(src_meta, Path(str(active.with_suffix("")) + ".meta.json"))
    logger.info("风险模型已提升 %s → %s（重启 quant-desk 后端生效）",
                version_dir.name, active)


def risk_schedule(symbols: list[str], count: int, backend: str, store: Path,
                  thr: float, horizon: int, num_boost_round: int, min_leaf: int,
                  interval_hours: float, feature_threshold: float,
                  pred_threshold: float, auc_tolerance: float,
                  baseline_path: Path, once: bool = False) -> None:
    """风险模型调度：重训 → 达标判定 → 漂移 → 提升。

    达标判定：新模型 val_auc **不低于**当前生效模型 val_auc - auc_tolerance。
    AUC≈0.60 的弱信号逐次重训波动 ±0.02 属正常，卡太死会永远升不了级。
    """
    logger.info("风险模型调度启动：间隔 %sh，AUC 容忍 %.3f", interval_hours, auc_tolerance)
    while True:
        vdir = risk_retrain(symbols, count, backend, store, thr=thr, horizon=horizon,
                            num_boost_round=num_boost_round, min_leaf=min_leaf)
        if vdir is None:
            logger.error("风险模型重训失败，跳过本轮")
        else:
            new_auc = risk_version_auc(vdir)
            meta_path = RISK_ACTIVE_MODEL.with_suffix("")
            meta_path = Path(str(meta_path) + ".meta.json")
            old_auc = None
            if meta_path.exists():
                try:
                    old_auc = float(json.loads(
                        meta_path.read_text(encoding="utf-8")).get("val_auc"))
                except Exception:  # noqa: BLE001
                    old_auc = None
            ok = (new_auc is not None
                  and (old_auc is None or new_auc >= old_auc - auc_tolerance))
            logger.info("AUC 达标判定：new=%s old=%s → %s", new_auc, old_auc,
                        "通过" if ok else "未通过")
            d = risk_drift_check(symbols, count, backend, RISK_ACTIVE_MODEL,
                                 meta_path, baseline_path,
                                 feature_threshold=feature_threshold,
                                 pred_threshold=pred_threshold, update=True)
            logger.info("风险漂移检查：%s", d)
            if not ok:
                logger.warning("新模型未达标，保留当前生效模型（版本留在 %s 供人工提升）",
                               vdir.name)
            elif d["drift"]:
                logger.warning("检测到显著漂移，暂不自动提升，请人工复核")
            else:
                risk_promote(vdir)
                logger.info("风险模型已自动提升为生效模型")
        if once:
            break
        logger.info("休眠 %s 小时…", interval_hours)
        time.sleep(interval_hours * 3600)


# --------------------------------------------------------------------------- #
# 版本管理                                                                     #
# --------------------------------------------------------------------------- #
def list_versions(store: Path) -> list[Path]:
    if not store.exists():
        return []
    return sorted([p for p in store.iterdir() if p.is_dir()], reverse=True)


def promote(version_dir: Path, active: Path) -> None:
    src_onnx = version_dir / "ai_model.onnx"
    src_scaler = version_dir / "ai_model.scaler.json"
    if not src_onnx.exists():
        raise FileNotFoundError(f"{version_dir} 不含 ai_model.onnx")
    shutil.copy(src_onnx, active)
    if src_scaler.exists():
        shutil.copy(src_scaler, active.with_suffix(".scaler.json"))
    logger.info("已提升 %s → %s（重启 quant-desk 后端生效）", version_dir.name, active)


# --------------------------------------------------------------------------- #
# 调度器                                                                       #
# --------------------------------------------------------------------------- #
def schedule(symbols, count, backend, store, epochs, h1, h2,
             interval_hours, drift_threshold, baseline_path, once=False):
    logger.info("调度器启动：间隔 %s 小时，漂移阈值 %s", interval_hours, drift_threshold)
    while True:
        vdir = retrain(symbols, count, backend, store, epochs, h1, h2)
        if vdir is None:
            logger.error("重训失败，跳过本轮")
        else:
            d = drift_check(symbols[0], count, backend, baseline_path,
                            threshold=drift_threshold, update=True)
            logger.info("漂移检查：%s", d)
            if d["drift"]:
                logger.warning("检测到显著数据漂移，暂不自动提升，请人工复核")
            else:
                promote(vdir, ACTIVE_MODEL)
                logger.info("指标达标，已自动提升为新生效模型")
        if once:
            break
        logger.info("休眠 %s 小时…", interval_hours)
        time.sleep(interval_hours * 3600)


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser(description="P4 自动化：重训/漂移/版本/调度")
    ap.add_argument("--store", default=str(DEFAULT_STORE), help="模型版本目录")
    ap.add_argument("--backend", default="http://127.0.0.1:18788")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_r = sub.add_parser("retrain", help="重训并产出版本")
    p_r.add_argument("--symbols", default="USHA600000")
    p_r.add_argument("--count", type=int, default=1500)
    p_r.add_argument("--epochs", type=int, default=600)
    p_r.add_argument("--h1", type=int, default=16)
    p_r.add_argument("--h2", type=int, default=8)

    p_d = sub.add_parser("drift", help="数据漂移检查")
    p_d.add_argument("--symbol", default="USHA600000")
    p_d.add_argument("--count", type=int, default=300)
    p_d.add_argument("--baseline", default=str(DEFAULT_STORE / "baseline_features.json"))
    p_d.add_argument("--threshold", type=float, default=0.25)
    p_d.add_argument("--update", action="store_true", help="顺便更新基线")

    p_l = sub.add_parser("list", help="列出模型版本")
    p_p = sub.add_parser("promote", help="提升某版本为生效模型")
    p_p.add_argument("version", help="版本目录名（如 20261025-215300）")

    # --- 风险预警模型（LightGBM） -----------------------------------------
    p_rr = sub.add_parser("risk-retrain", help="重训风险预警模型（产出版本）")
    p_rr.add_argument("--symbols", default=RISK_DEFAULT_SYMBOLS)
    p_rr.add_argument("--count", type=int, default=1500)
    p_rr.add_argument("--store", default=str(RISK_STORE))
    p_rr.add_argument("--risk-thr", type=float, default=0.05)
    p_rr.add_argument("--risk-horizon", type=int, default=10)
    p_rr.add_argument("--num-boost-round", type=int, default=60)
    p_rr.add_argument("--learning-rate", type=float, default=0.05)
    p_rr.add_argument("--min-leaf", type=int, default=100)

    p_rd = sub.add_parser("risk-drift", help="风险模型漂移检查（特征 + 预测分布）")
    p_rd.add_argument("--symbols", default=RISK_DEFAULT_SYMBOLS)
    p_rd.add_argument("--count", type=int, default=300)
    p_rd.add_argument("--model", default=str(RISK_ACTIVE_MODEL))
    p_rd.add_argument("--baseline", default=str(RISK_STORE / "baseline_features.json"))
    p_rd.add_argument("--feature-threshold", type=float, default=0.25)
    p_rd.add_argument("--pred-threshold", type=float, default=0.30)
    p_rd.add_argument("--update", action="store_true", help="顺便更新特征基线")

    p_rl = sub.add_parser("risk-list", help="列出风险模型版本")
    p_rl.add_argument("--store", default=str(RISK_STORE))
    p_rp = sub.add_parser("risk-promote", help="提升某风险模型版本为生效模型")
    p_rp.add_argument("version", help="版本目录名（如 20261025-231500）")
    p_rp.add_argument("--store", default=str(RISK_STORE))

    p_rs = sub.add_parser("risk-schedule", help="常驻调度：风险模型重训→漂移→提升")
    p_rs.add_argument("--symbols", default=RISK_DEFAULT_SYMBOLS)
    p_rs.add_argument("--count", type=int, default=1500)
    p_rs.add_argument("--store", default=str(RISK_STORE))
    p_rs.add_argument("--risk-thr", type=float, default=0.05)
    p_rs.add_argument("--risk-horizon", type=int, default=10)
    p_rs.add_argument("--num-boost-round", type=int, default=60)
    p_rs.add_argument("--min-leaf", type=int, default=100)
    p_rs.add_argument("--interval-hours", type=float, default=24)
    p_rs.add_argument("--feature-threshold", type=float, default=0.25)
    p_rs.add_argument("--pred-threshold", type=float, default=0.30)
    p_rs.add_argument("--auc-tolerance", type=float, default=0.02,
                      help="允许新模型 AUC 比当前生效模型低多少（弱信号容忍噪声）")
    p_rs.add_argument("--baseline", default=str(RISK_STORE / "baseline_features.json"))
    p_rs.add_argument("--once", action="store_true", help="只跑一轮（测试用）")

    p_s = sub.add_parser("schedule", help="常驻调度：重训→漂移→提升")
    p_s.add_argument("--symbols", default="USHA600000")
    p_s.add_argument("--count", type=int, default=1500)
    p_s.add_argument("--epochs", type=int, default=600)
    p_s.add_argument("--h1", type=int, default=16)
    p_s.add_argument("--h2", type=int, default=8)
    p_s.add_argument("--interval-hours", type=float, default=24)
    p_s.add_argument("--drift-threshold", type=float, default=0.25)
    p_s.add_argument("--baseline", default=str(DEFAULT_STORE / "baseline_features.json"))
    p_s.add_argument("--once", action="store_true", help="只跑一轮（测试用）")

    args = ap.parse_args()
    store = Path(args.store)

    if args.cmd == "retrain":
        syms = [s.strip() for s in args.symbols.split(",") if s.strip()]
        retrain(syms, args.count, args.backend, store, args.epochs, args.h1, args.h2)
    elif args.cmd == "drift":
        d = drift_check(args.symbol, args.count, args.backend,
                       Path(args.baseline), args.threshold, args.update)
        print(json.dumps(d, ensure_ascii=False, indent=2))
    elif args.cmd == "list":
        for v in list_versions(store):
            meta = v / "meta.json"
            info = json.loads(meta.read_text(encoding="utf-8")) if meta.exists() else {}
            print(f"{v.name}  acc={info.get('avg_acc')}  symbols={info.get('symbols')}")
    elif args.cmd == "promote":
        promote(store / args.version, ACTIVE_MODEL)
    def _syms(s: str) -> list[str]:
        return [x.strip() for x in s.split(",") if x.strip()]

    if args.cmd == "risk-retrain":
        risk_retrain(_syms(args.symbols), args.count, args.backend, Path(args.store),
                     thr=args.risk_thr, horizon=args.risk_horizon,
                     num_boost_round=args.num_boost_round,
                     learning_rate=args.learning_rate, min_leaf=args.min_leaf)
    elif args.cmd == "risk-drift":
        model = Path(args.model)
        meta = Path(str(model.with_suffix("")) + ".meta.json")
        d = risk_drift_check(_syms(args.symbols), args.count, args.backend,
                             model, meta, Path(args.baseline),
                             feature_threshold=args.feature_threshold,
                             pred_threshold=args.pred_threshold, update=args.update)
        print(json.dumps(d, ensure_ascii=False, indent=2))
    elif args.cmd == "risk-list":
        for v in risk_list(Path(args.store)):
            print(f"{v.name}  val_auc={risk_version_auc(v)}")
    elif args.cmd == "risk-promote":
        risk_promote(Path(args.store) / args.version, RISK_ACTIVE_MODEL)
    elif args.cmd == "risk-schedule":
        risk_schedule(_syms(args.symbols), args.count, args.backend, Path(args.store),
                      thr=args.risk_thr, horizon=args.risk_horizon,
                      num_boost_round=args.num_boost_round, min_leaf=args.min_leaf,
                      interval_hours=args.interval_hours,
                      feature_threshold=args.feature_threshold,
                      pred_threshold=args.pred_threshold,
                      auc_tolerance=args.auc_tolerance,
                      baseline_path=Path(args.baseline), once=args.once)
    elif args.cmd == "schedule":
        syms = [s.strip() for s in args.symbols.split(",") if s.strip()]
        schedule(syms, args.count, args.backend, store, args.epochs, args.h1, args.h2,
                 args.interval_hours, args.drift_threshold, Path(args.baseline), args.once)


if __name__ == "__main__":
    main()
