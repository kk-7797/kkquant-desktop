"""训练 worker：轮询 ModelTrainingJob 并执行「领取 → 取数 → 训练 → 回调」闭环。

用法::

    # 单轮（调试/CI）
    python -m quant_desk.training.worker --base-url http://127.0.0.1:8190 --once

    # 常驻轮询
    python -m quant_desk.training.worker --base-url http://127.0.0.1:8190 --interval 30

环境变量：``QD_TRAINING_BASE_URL`` / ``QD_TRAINING_TOKEN`` / ``QD_ARTIFACT_DIR``。

设计要点
--------
- **默认 trainer 复用** :func:`quant_desk.ai.train.run_training`（Transformer→TCN
  知识蒸馏 + ONNX 导出），与 CLI 同一实现，避免两条训练路径漂移。
- **trainer 可注入**：测试传入桩（``(rows, *, job_id, out_dir) -> (uri, metrics)``），
  无需 torch 即可验证编排逻辑。
- **失败必回调**：取数失败、训练抛异常都回调 ``fail``（模型回退 DRAFT 等人工），
  绝不让任务停留在 RUNNING。
- **单任务异常不阻断整轮**：:meth:`TrainingWorker.run_once` 逐个任务隔离异常。
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

from .client import TrainingJobClient
from .dataset import DatasetError, load_rows

logger = logging.getLogger(__name__)

#: trainer 签名：入参 rows + job_id/out_dir，返回 (artifact_uri, metrics_dict)
TrainerFn = Callable[[list[dict]], "tuple[str, dict]"]

# 训练超参数默认值（与 quant_desk.ai.train CLI 默认一致）
DEFAULT_WINDOW = 30
DEFAULT_HORIZON = 5
DEFAULT_EPOCHS = 30
DEFAULT_LR = 1e-3
DEFAULT_ALPHA = 0.7
DEFAULT_TEMPERATURE = 4.0


def default_trainer(
    rows: list[dict],
    *,
    job_id: int | str,
    out_dir: str,
    window: int = DEFAULT_WINDOW,
    horizon: int = DEFAULT_HORIZON,
    epochs: int = DEFAULT_EPOCHS,
    lr: float = DEFAULT_LR,
    alpha: float = DEFAULT_ALPHA,
    temperature: float = DEFAULT_TEMPERATURE,
) -> tuple[str, dict]:
    """默认 trainer：Transformer→TCN 蒸馏 + ONNX 导出（复用 ai.train.run_training）。

    延迟 import ``quant_desk.ai.train``：该模块经 ``models`` 依赖 torch，
    保持 worker 包在无 torch 环境（编排/测试）下可导入。
    """
    from quant_desk.ai import train as train_mod

    out = Path(out_dir) / f"model_{job_id}.onnx"
    summary = train_mod.run_training(
        rows,
        window=window,
        horizon=horizon,
        epochs=epochs,
        lr=lr,
        alpha=alpha,
        temperature=temperature,
        out=out,
    )
    return str(out), summary


class TrainingWorker:
    """把单个训练任务跑完并回调 Java 侧。

    Parameters
    ----------
    client:
        :class:`~quant_desk.training.client.TrainingJobClient` 实例。
    trainer:
        可选的训练函数；缺省用 :func:`default_trainer`（torch 蒸馏 pipeline）。
    artifact_dir:
        模型产物目录（默认 ``$QD_ARTIFACT_DIR`` 或 ``~/.quant-desk/models``）。
    其余超参数透传给默认 trainer（注入 trainer 时忽略）。
    """

    def __init__(
        self,
        client: TrainingJobClient,
        *,
        trainer: TrainerFn | None = None,
        artifact_dir: str | None = None,
        window: int = DEFAULT_WINDOW,
        horizon: int = DEFAULT_HORIZON,
        epochs: int = DEFAULT_EPOCHS,
        lr: float = DEFAULT_LR,
        alpha: float = DEFAULT_ALPHA,
        temperature: float = DEFAULT_TEMPERATURE,
    ) -> None:
        self._client = client
        self._artifact_dir = Path(
            artifact_dir
            or os.environ.get("QD_ARTIFACT_DIR")
            or (Path.home() / ".quant-desk" / "models")
        )
        self._hp = {
            "window": window,
            "horizon": horizon,
            "epochs": epochs,
            "lr": lr,
            "alpha": alpha,
            "temperature": temperature,
        }
        self._trainer = trainer

    # ------------------------------------------------------------------ #
    # 单任务                                                               #
    # ------------------------------------------------------------------ #

    def process_job(self, job: dict) -> str:
        """处理单个任务，返回 ``"completed"`` / ``"skipped"`` / ``"failed"``。

        任何取数/训练异常都回调 ``fail`` 后返回 ``"failed"``，保证任务不会
        停留在 RUNNING；领取竞争失败返回 ``"skipped"``（无副作用）。
        """
        job_id = job.get("job_id")
        model_id = job.get("model_id")
        logger.info("处理训练任务 jobId=%s modelId=%s", job_id, model_id)

        # 1) 领取（PENDING → RUNNING；竞争失败直接跳过）
        if not self._client.claim(job_id):
            logger.info("jobId=%s 领取失败（已被其他 worker 领取或状态非 PENDING），跳过", job_id)
            return "skipped"

        # 2) 校验数据集位置（HTTP submit 未传 datasetUri 时这里拦下并明确报因）
        dataset_uri = job.get("dataset_uri")
        if not dataset_uri:
            reason = (
                "dataset_uri 为空：Controller.SubmitReq 未携带数据集位置，"
                "需经服务端 4 参 submit(modelId, featureDef, datasetWindow, datasetUri) 预置"
            )
            logger.warning("jobId=%s %s", job_id, reason)
            self._client.fail(job_id, reason)
            return "failed"

        # 3) 从共享存储读取数据集
        try:
            rows = load_rows(dataset_uri)
            if not rows:
                raise DatasetError(f"数据集为空：{dataset_uri}")
        except DatasetError as exc:
            logger.warning("jobId=%s 读取数据集失败：%s", job_id, exc)
            self._client.fail(job_id, f"读取数据集失败：{exc}")
            return "failed"

        # 4) 训练 / 蒸馏 / 导出
        try:
            artifact_uri, metrics = self._invoke_trainer(rows, job_id=job_id)
        except Exception as exc:  # noqa: BLE001 —— 训练任何异常都回调失败
            logger.exception("jobId=%s 训练失败", job_id)
            self._client.fail(job_id, f"训练失败：{type(exc).__name__}: {exc}")
            return "failed"

        # 5) 成功回调（metrics 序列化为 JSON 字符串，对应 Java DTO 的 String 字段）
        self._client.complete(
            job_id, str(artifact_uri), json.dumps(metrics, ensure_ascii=False)
        )
        logger.info("jobId=%s 训练完成 artifact=%s metrics=%s", job_id, artifact_uri, metrics)
        return "completed"

    def _invoke_trainer(self, rows: list[dict], *, job_id) -> tuple[str, dict]:
        if self._trainer is not None:
            return self._trainer(rows, job_id=job_id, out_dir=str(self._artifact_dir))
        return default_trainer(
            rows, job_id=job_id, out_dir=str(self._artifact_dir), **self._hp
        )

    # ------------------------------------------------------------------ #
    # 轮询循环                                                             #
    # ------------------------------------------------------------------ #

    def run_once(self) -> list[dict]:
        """跑一轮：取全部 PENDING 任务并逐个处理，返回 ``[{job_id, status}, ...]``。

        单个任务异常（含回调本身异常）被隔离并标记 ``failed``，不阻断其余任务。
        """
        jobs = self._client.pending()
        results: list[dict] = []
        for job in jobs:
            job_id = job.get("job_id")
            try:
                status = self.process_job(job)
            except Exception as exc:  # noqa: BLE001 —— 单任务异常不阻断整轮
                logger.exception("jobId=%s 处理过程出错", job_id)
                status = "failed"
                try:
                    self._client.fail(
                        job_id, f"worker 异常：{type(exc).__name__}: {exc}"
                    )
                except Exception:  # noqa: BLE001 —— 回调也失败只能记录
                    logger.exception("jobId=%s 失败回调也失败", job_id)
            results.append({"job_id": job_id, "status": status})
        if results:
            logger.info("本轮处理 %d 个任务：%s", len(results), results)
        return results

    def run_forever(self, interval: float = 30.0) -> None:
        """常驻轮询直到 KeyboardInterrupt。"""
        logger.info("训练 worker 启动，轮询间隔 %.0fs（Ctrl-C 退出）", interval)
        try:
            while True:
                self.run_once()
                time.sleep(interval)
        except KeyboardInterrupt:
            logger.info("收到退出信号，worker 停止")


# --------------------------------------------------------------------------- #
# CLI                                                                          #
# --------------------------------------------------------------------------- #

def main() -> None:
    ap = argparse.ArgumentParser(
        description="ModelTrainingJob 训练 worker（轮询 → 领取 → 训练 → 回调）"
    )
    ap.add_argument(
        "--base-url",
        default=os.environ.get("QD_TRAINING_BASE_URL", "http://127.0.0.1:8190"),
        help="kk-quant-strategy 基址（默认 http://127.0.0.1:8190）",
    )
    ap.add_argument("--token", default=os.environ.get("QD_TRAINING_TOKEN"),
                    help="可选 Bearer token（网关鉴权场景）")
    ap.add_argument("--interval", type=float, default=30.0, help="轮询间隔秒数")
    ap.add_argument("--once", action="store_true", help="只跑一轮（调试/CI）")
    ap.add_argument("--artifact-dir", default=os.environ.get("QD_ARTIFACT_DIR"),
                    help="模型产物目录（默认 ~/.quant-desk/models）")
    ap.add_argument("--window", type=int, default=DEFAULT_WINDOW)
    ap.add_argument("--horizon", type=int, default=DEFAULT_HORIZON)
    ap.add_argument("--epochs", type=int, default=DEFAULT_EPOCHS)
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )

    with TrainingJobClient(args.base_url, token=args.token) as client:
        worker = TrainingWorker(
            client,
            artifact_dir=args.artifact_dir,
            window=args.window,
            horizon=args.horizon,
            epochs=args.epochs,
        )
        if args.once:
            print(json.dumps(worker.run_once(), ensure_ascii=False))
        else:
            worker.run_forever(args.interval)


if __name__ == "__main__":
    main()
