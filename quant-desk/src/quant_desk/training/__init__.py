"""ModelTrainingJob 训练 worker——D2/D3 编排闭环的 Python 侧。

对接 kk-quant-strategy 的 ``/quant/training/jobs`` 接口（ModelTrainingJobController）：

    GET  /pending          轮询待训练任务（含 dataset_uri）
    POST /{jobId}/claim    领取（PENDING → RUNNING，防重复执行）
    POST /{jobId}/complete 成功回调（回写 artifact_uri + metrics_json）
    POST /{jobId}/fail     失败回调（模型回退 DRAFT）

「共享存储 + worker 轮询」：特征数据可达 GB 级不经 HTTP 传输，
Java 侧只传数据集位置（dataset_uri），由本 worker 自行读取后训练/蒸馏。

用法::

    python -m quant_desk.training.worker --base-url http://127.0.0.1:8190 --once
"""

from __future__ import annotations

from .client import SUCCESS_CODE, TrainingApiError, TrainingJobClient
from .dataset import DatasetError, load_rows
from .worker import TrainingWorker, default_trainer

__all__ = [
    "SUCCESS_CODE",
    "TrainingApiError",
    "TrainingJobClient",
    "DatasetError",
    "load_rows",
    "TrainingWorker",
    "default_trainer",
]
