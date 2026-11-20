"""TrainingWorker 编排测试（桩 client + 桩 trainer，不依赖 torch）。

覆盖五条路径：成功回调 / 领取竞争跳过 / 缺 dataset_uri / 取数失败 / 训练异常，
外加 run_once 聚合与单任务异常隔离，以及默认 trainer 的接线。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from quant_desk.training import worker as worker_mod
from quant_desk.training.client import TrainingApiError
from quant_desk.training.worker import TrainingWorker

_COLUMNS = ["date", "open", "high", "low", "close", "volume", "amount"]


class StubClient:
    """记录全部调用的 TrainingJobClient 替身。"""

    def __init__(self, jobs: list[dict], *, claim_results: dict | None = None,
                 claim_raises: set | None = None) -> None:
        self._jobs = list(jobs)
        self._claim_results = claim_results or {}
        self._claim_raises = claim_raises or set()
        self.claim_calls: list = []
        self.completed: list[tuple] = []
        self.failed: list[tuple] = []

    def pending(self) -> list[dict]:
        return list(self._jobs)

    def claim(self, job_id) -> bool:
        self.claim_calls.append(job_id)
        if job_id in self._claim_raises:
            raise TrainingApiError(f"claim 网络错误 job={job_id}", code=None)
        return self._claim_results.get(job_id, True)

    def complete(self, job_id, artifact_uri, metrics_json) -> None:
        self.completed.append((job_id, artifact_uri, metrics_json))

    def fail(self, job_id, error_msg) -> None:
        self.failed.append((job_id, error_msg))


def _stub_trainer(rows: list[dict], *, job_id, out_dir: str) -> tuple[str, dict]:
    assert rows, "trainer 应收到非空 rows"
    out = Path(out_dir) / f"model_{job_id}.onnx"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"stub-onnx-bytes")
    return str(out), {"teacher_acc": 0.5, "student_acc": 0.55, "stub": True}


def _write_csv(tmp_path, n: int = 5, name: str = "ds.csv") -> str:
    path = tmp_path / name
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=_COLUMNS)
        writer.writeheader()
        for i in range(n):
            writer.writerow({
                "date": 20250101 + i, "open": 10.0 + i, "high": 10.5 + i,
                "low": 9.5 + i, "close": 10.0 + i, "volume": 1000 + i,
                "amount": 10000.0 + i,
            })
    return str(path)


def _job(job_id: int, dataset_uri: str | None) -> dict:
    return {
        "job_id": job_id,
        "model_id": 100 + job_id,
        "feature_def": '{"v": 1}',
        "dataset_window": "2024-01-01~2025-12-31",
        "dataset_uri": dataset_uri,
        "status": "PENDING",
    }


def _worker(client, tmp_path, **kwargs) -> TrainingWorker:
    kwargs.setdefault("trainer", _stub_trainer)
    kwargs.setdefault("artifact_dir", str(tmp_path / "artifacts"))
    return TrainingWorker(client, **kwargs)


# --------------------------------------------------------------------------- #
# 单任务五条路径                                                                 #
# --------------------------------------------------------------------------- #

def test_success_path_completes_with_artifact_and_metrics(tmp_path) -> None:
    uri = _write_csv(tmp_path)
    client = StubClient([_job(1, uri)])
    worker = _worker(client, tmp_path)

    assert worker.process_job(client.pending()[0]) == "completed"

    assert client.claim_calls == [1]
    assert len(client.completed) == 1 and client.failed == []
    job_id, artifact_uri, metrics_json = client.completed[0]
    assert job_id == 1
    assert artifact_uri.endswith("model_1.onnx")
    assert Path(artifact_uri).read_bytes() == b"stub-onnx-bytes"  # 产物真实落盘
    metrics = json.loads(metrics_json)  # Java DTO 是 String，必须是 JSON 字符串
    assert metrics == {"teacher_acc": 0.5, "student_acc": 0.55, "stub": True}


def test_claim_lost_skips_without_side_effects(tmp_path) -> None:
    uri = _write_csv(tmp_path)
    client = StubClient([_job(2, uri)], claim_results={2: False})
    worker = _worker(client, tmp_path)

    assert worker.process_job(client.pending()[0]) == "skipped"
    assert client.claim_calls == [2]
    assert client.completed == [] and client.failed == []  # 无任何回调副作用


def test_missing_dataset_uri_fails_with_reason(tmp_path) -> None:
    client = StubClient([_job(3, None)])
    worker = _worker(client, tmp_path)

    assert worker.process_job(client.pending()[0]) == "failed"
    assert client.completed == []
    assert len(client.failed) == 1
    job_id, reason = client.failed[0]
    assert job_id == 3
    assert "dataset_uri 为空" in reason


def test_dataset_load_error_fails(tmp_path) -> None:
    client = StubClient([_job(4, str(tmp_path / "missing.csv"))])
    worker = _worker(client, tmp_path)

    assert worker.process_job(client.pending()[0]) == "failed"
    job_id, reason = client.failed[0]
    assert job_id == 4
    assert "读取数据集失败" in reason


def test_empty_dataset_fails(tmp_path) -> None:
    path = tmp_path / "empty.csv"
    path.write_text(",".join(_COLUMNS) + "\n", encoding="utf-8")
    client = StubClient([_job(5, str(path))])
    worker = _worker(client, tmp_path)

    assert worker.process_job(client.pending()[0]) == "failed"
    assert "数据集为空" in client.failed[0][1]


def test_trainer_exception_fails_with_type(tmp_path) -> None:
    uri = _write_csv(tmp_path)

    def _boom(rows, *, job_id, out_dir):
        raise RuntimeError("CUDA OOM")

    client = StubClient([_job(6, uri)])
    worker = _worker(client, tmp_path, trainer=_boom)

    assert worker.process_job(client.pending()[0]) == "failed"
    job_id, reason = client.failed[0]
    assert job_id == 6
    assert "训练失败" in reason and "RuntimeError" in reason and "CUDA OOM" in reason


# --------------------------------------------------------------------------- #
# run_once 聚合与异常隔离                                                        #
# --------------------------------------------------------------------------- #

def test_run_once_aggregates_statuses_in_order(tmp_path) -> None:
    good = _write_csv(tmp_path, name="good.csv")
    jobs = [
        _job(10, good),
        _job(11, good),                       # claim 竞争失败
        _job(12, None),                       # 缺 dataset_uri
        _job(13, str(tmp_path / "nope.csv")),  # 取数失败
    ]
    client = StubClient(jobs, claim_results={11: False})
    worker = _worker(client, tmp_path)

    results = worker.run_once()

    assert results == [
        {"job_id": 10, "status": "completed"},
        {"job_id": 11, "status": "skipped"},
        {"job_id": 12, "status": "failed"},
        {"job_id": 13, "status": "failed"},
    ]
    assert [j for j, _, _ in client.completed] == [10]
    assert sorted(j for j, _ in client.failed) == [12, 13]


def test_run_once_isolates_claim_exception(tmp_path) -> None:
    """claim 抛网络异常：该任务标记 failed 并回调，其余任务照常处理。"""
    good = _write_csv(tmp_path)
    jobs = [_job(20, good), _job(21, good)]
    client = StubClient(jobs, claim_raises={20})
    worker = _worker(client, tmp_path)

    results = worker.run_once()

    assert results == [
        {"job_id": 20, "status": "failed"},
        {"job_id": 21, "status": "completed"},
    ]
    assert client.failed[0][0] == 20
    assert "worker 异常" in client.failed[0][1]
    assert [j for j, _, _ in client.completed] == [21]


# --------------------------------------------------------------------------- #
# 默认 trainer 接线                                                             #
# --------------------------------------------------------------------------- #

def test_default_trainer_used_when_no_trainer_injected(tmp_path, monkeypatch) -> None:
    """未注入 trainer 时走 default_trainer（延迟 import ai.train，此处猴桩验证接线）。"""
    calls = {}

    def _fake_default_trainer(rows, *, job_id, out_dir, **hp):
        calls["rows"] = len(rows)
        calls["job_id"] = job_id
        calls["out_dir"] = out_dir
        calls["hp"] = hp
        return "/fake/model.onnx", {"stub": True}

    monkeypatch.setattr(worker_mod, "default_trainer", _fake_default_trainer)

    uri = _write_csv(tmp_path, n=6)
    client = StubClient([_job(30, uri)])
    worker = TrainingWorker(
        client,
        artifact_dir=str(tmp_path / "art"),
        window=20,
        horizon=3,
        epochs=5,
    )

    assert worker.process_job(client.pending()[0]) == "completed"
    assert calls["job_id"] == 30
    assert calls["rows"] == 6
    assert calls["out_dir"] == str(tmp_path / "art")
    assert calls["hp"]["window"] == 20 and calls["hp"]["epochs"] == 5
