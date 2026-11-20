"""端到端：真实 HTTP 下跑通「worker ↔ Java API」闭环。

用 stdlib ``http.server`` 模拟 kk-quant-strategy 的 ``/quant/training/jobs``
四个端点（内存任务库 + R 信封 + 状态机），不依赖 Spring/Nacos/MySQL：

    job1: 正常数据集        → PENDING → RUNNING → SUCCESS（回写 artifact_uri/metrics_json）
    job2: 数据集文件缺失     → PENDING → RUNNING → FAILED（error_msg 记录原因）
    job3: 领取竞争（服务端拒绝）→ 保持 PENDING，worker 无副作用跳过

同时验证客户端对 camelCase 字段（Java 默认 Jackson 无命名策略）的真实解析。
"""

from __future__ import annotations

import csv
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest

from quant_desk.training import TrainingJobClient, TrainingWorker

_COLUMNS = ["date", "open", "high", "low", "close", "volume", "amount"]


# --------------------------------------------------------------------------- #
# Java API 模拟服务                                                             #
# --------------------------------------------------------------------------- #

class _JavaApiDouble:
    """内存版 ModelTrainingJobController：R 信封 + PENDING→RUNNING→SUCCESS/FAILED。"""

    def __init__(self) -> None:
        self.jobs: dict[int, dict] = {}
        self._next_id = 0
        self.claim_log: list[int] = []

    def add_job(self, *, dataset_uri: str | None = None, reject_claim: bool = False) -> int:
        self._next_id += 1
        jid = self._next_id
        self.jobs[jid] = {
            "jobId": jid,
            "modelId": 100 + jid,
            "featureDef": '{"factor": "momentum_20"}',
            "datasetWindow": "2024-01-01~2025-12-31",
            "datasetUri": dataset_uri,
            "status": "PENDING",
            "artifactUri": None,
            "metricsJson": None,
            "errorMsg": None,
            "createTime": "2026-10-25 22:00:00",
            "_reject_claim": reject_claim,  # 模拟「pending 与 claim 之间被别人抢走」
        }
        return jid

    # -- 端点实现（与 ModelTrainingJobService 语义一致） -- #

    def pending(self) -> list[dict]:
        return [
            self._public(job)
            for _, job in sorted(self.jobs.items())
            if job["status"] == "PENDING"
        ]

    def claim(self, jid: int) -> tuple[bool, int, str]:
        self.claim_log.append(jid)
        job = self.jobs.get(jid)
        if job is None:
            return False, 500, "任务不存在"
        if job["_reject_claim"] or job["status"] != "PENDING":
            return False, 400, "claim-failed"  # R.fail
        job["status"] = "RUNNING"
        return True, 200, "操作成功"

    def complete(self, jid: int, body: dict) -> tuple[bool, int, str]:
        job = self.jobs.get(jid)
        if job is None:
            return False, 500, "任务不存在"
        job["status"] = "SUCCESS"
        job["artifactUri"] = body.get("artifactUri")
        job["metricsJson"] = body.get("metricsJson")
        return True, 200, "操作成功"

    def fail(self, jid: int, body: dict) -> tuple[bool, int, str]:
        job = self.jobs.get(jid)
        if job is None:
            return False, 500, "任务不存在"
        job["status"] = "FAILED"
        job["errorMsg"] = body.get("errorMsg")
        return True, 200, "操作成功"

    @staticmethod
    def _public(job: dict) -> dict:
        return {k: v for k, v in job.items() if not k.startswith("_")}


def _make_handler(double: _JavaApiDouble):
    class _Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # 静音请求日志
            pass

        def _route(self) -> str:
            """取请求路径。兼容 origin-form（/path）与 absolute-form
            （http://host/path，RFC 7230 §5.3.2 代理转发形态——本沙箱的
            透明代理会把 keep-alive 连接上的请求行改写成后者）。"""
            return urlsplit(self.path).path or "/"

        def _send(self, code: int, msg: str, data) -> None:
            payload = json.dumps(
                {"code": code, "msg": msg, "data": data}, ensure_ascii=False
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            if self._route() == "/quant/training/jobs/pending":
                self._send(200, "操作成功", double.pending())
            else:
                self._send(404, "资源不存在", None)

        def do_POST(self) -> None:
            parts = self._route().strip("/").split("/")
            # /quant/training/jobs/{id}/{action}
            if len(parts) != 5 or parts[:3] != ["quant", "training", "jobs"]:
                self._send(404, "资源不存在", None)
                return
            try:
                jid = int(parts[3])
            except ValueError:
                self._send(400, "jobId 非法", None)
                return
            action = parts[4]
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")

            if action == "claim":
                ok, code, msg = double.claim(jid)
                self._send(code, msg, ok if code == 200 else None)
            elif action == "complete":
                ok, code, msg = double.complete(jid, body)
                self._send(code, msg, ok if code == 200 else None)
            elif action == "fail":
                ok, code, msg = double.fail(jid, body)
                self._send(code, msg, ok if code == 200 else None)
            else:
                self._send(404, "资源不存在", None)

    return _Handler


# --------------------------------------------------------------------------- #
# 端到端用例                                                                    #
# --------------------------------------------------------------------------- #

def _write_dataset(path, n: int = 40) -> str:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=_COLUMNS)
        writer.writeheader()
        for i in range(n):
            writer.writerow({
                "date": 20250101 + i,
                "open": 10.0 + 0.05 * i,
                "high": 10.4 + 0.05 * i,
                "low": 9.7 + 0.05 * i,
                "close": 10.0 + 0.05 * i,
                "volume": 100000 + i,
                "amount": 1000000.0 + i,
            })
    return str(path)


def _stub_trainer(rows: list[dict], *, job_id, out_dir: str) -> tuple[str, dict]:
    from pathlib import Path

    out = Path(out_dir) / f"model_{job_id}.onnx"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"onnx-stub")
    return str(out), {
        "teacher_acc": 0.51,
        "student_acc": 0.53,
        "params_teacher": 100673,
        "params_student": 13281,
        "rows": len(rows),
    }


@pytest.fixture()
def api_server():
    double = _JavaApiDouble()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(double))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield double, f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_worker_closes_the_loop_over_real_http(api_server, tmp_path) -> None:
    double, base_url = api_server
    dataset = _write_dataset(tmp_path / "m1.csv")

    j_ok = double.add_job(dataset_uri=dataset)
    j_bad_data = double.add_job(dataset_uri=str(tmp_path / "missing.csv"))
    j_race = double.add_job(dataset_uri=dataset, reject_claim=True)

    with TrainingJobClient(base_url) as client:
        worker = TrainingWorker(
            client,
            trainer=_stub_trainer,
            artifact_dir=str(tmp_path / "artifacts"),
        )
        results = worker.run_once()

    # 1) worker 侧结果
    assert results == [
        {"job_id": j_ok, "status": "completed"},
        {"job_id": j_bad_data, "status": "failed"},
        {"job_id": j_race, "status": "skipped"},
    ]
    assert double.claim_log == [j_ok, j_bad_data, j_race]  # 三个任务都尝试了领取

    # 2) 服务端状态机真的被推动（真实 HTTP 往返，非内存直调）
    ok_job = double.jobs[j_ok]
    assert ok_job["status"] == "SUCCESS"
    assert ok_job["artifactUri"].endswith(f"model_{j_ok}.onnx")
    metrics = json.loads(ok_job["metricsJson"])
    assert metrics["teacher_acc"] == 0.51 and metrics["rows"] == 40
    assert (tmp_path / "artifacts" / f"model_{j_ok}.onnx").read_bytes() == b"onnx-stub"

    bad_job = double.jobs[j_bad_data]
    assert bad_job["status"] == "FAILED"
    assert "读取数据集失败" in bad_job["errorMsg"]

    race_job = double.jobs[j_race]
    assert race_job["status"] == "PENDING"  # 领取被拒，任务原封不动
    assert race_job["errorMsg"] is None
