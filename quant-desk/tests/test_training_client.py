"""TrainingJobClient 契约测试（httpx.MockTransport，不起真实服务）。

锁定与 Java ModelTrainingJobController 的 HTTP 契约：
- R 信封 ``code == 200`` 为成功；``pending`` 返回 job 列表（camelCase/snake_case 双兼容）
- ``claim``：200 → True；400（claim-failed，竞争失败）→ False；其他码 → TrainingApiError
- ``complete`` / ``fail``：请求体字段名 ``artifactUri`` / ``metricsJson`` / ``errorMsg``
  与 URL 路径正确（Java DTO 为 String 字段，metrics 必须是 JSON 字符串）
"""

from __future__ import annotations

import json

import httpx
import pytest

from quant_desk.training.client import (
    FAIL_CODE,
    SUCCESS_CODE,
    TrainingApiError,
    TrainingJobClient,
    normalize_job,
)

BASE = "http://strategy.test:8190"


def _client(handler) -> TrainingJobClient:
    return TrainingJobClient(
        BASE,
        client=httpx.Client(
            transport=httpx.MockTransport(handler), base_url=BASE
        ),
    )


def _ok(data):
    return httpx.Response(200, json={"code": SUCCESS_CODE, "msg": "操作成功", "data": data})


# --------------------------------------------------------------------------- #
# pending                                                                      #
# --------------------------------------------------------------------------- #

def test_pending_parses_jobs_and_normalizes_camelcase() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["method"] = request.method
        return _ok([
            {
                "jobId": 7,
                "modelId": 42,
                "featureDef": '{"v": 1}',
                "datasetWindow": "2024-01-01~2025-12-31",
                "datasetUri": "file:///shared/datasets/m42.parquet",
                "status": "PENDING",
            }
        ])

    with _client(handler) as client:
        jobs = client.pending()

    assert seen == {"path": "/quant/training/jobs/pending", "method": "GET"}
    assert len(jobs) == 1
    job = jobs[0]
    assert job["job_id"] == 7
    assert job["model_id"] == 42
    assert job["dataset_uri"] == "file:///shared/datasets/m42.parquet"
    assert job["status"] == "PENDING"


def test_pending_accepts_snake_case_jobs() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return _ok([{"job_id": 8, "dataset_uri": "/s/m8.csv", "status": "PENDING"}])

    with _client(handler) as client:
        jobs = client.pending()

    assert jobs[0]["job_id"] == 8
    assert jobs[0]["dataset_uri"] == "/s/m8.csv"


def test_pending_empty_list_ok() -> None:
    with _client(lambda r: _ok([])) as client:
        assert client.pending() == []


def test_pending_error_envelope_raises_with_code() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"code": 500, "msg": "操作失败", "data": None})

    with _client(handler) as client:
        with pytest.raises(TrainingApiError) as exc_info:
            client.pending()
    assert exc_info.value.code == 500
    assert "500" in str(exc_info.value)


def test_pending_non_json_response_raises() -> None:
    with _client(lambda r: httpx.Response(200, text="<html>gateway</html>")) as client:
        with pytest.raises(TrainingApiError, match="非 JSON"):
            client.pending()


def test_pending_missing_envelope_raises() -> None:
    with _client(lambda r: httpx.Response(200, json={"unexpected": 1})) as client:
        with pytest.raises(TrainingApiError, match="R 信封"):
            client.pending()


# --------------------------------------------------------------------------- #
# claim                                                                        #
# --------------------------------------------------------------------------- #

def test_claim_success_returns_true() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        return _ok(True)

    with _client(handler) as client:
        assert client.claim(7) is True
    assert seen["path"] == "/quant/training/jobs/7/claim"


def test_claim_fail_code_returns_false() -> None:
    """R.fail("claim-failed")=400：任务已被领取，按协议返回 False 而非抛异常。"""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"code": FAIL_CODE, "msg": "claim-failed", "data": None})

    with _client(handler) as client:
        assert client.claim(7) is False


def test_claim_server_error_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"code": 500, "msg": "boom", "data": None})

    with _client(handler) as client:
        with pytest.raises(TrainingApiError) as exc_info:
            client.claim(7)
    assert exc_info.value.code == 500


# --------------------------------------------------------------------------- #
# complete / fail                                                              #
# --------------------------------------------------------------------------- #

def test_complete_posts_expected_body_and_path() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return _ok(True)

    with _client(handler) as client:
        client.complete(7, "/shared/models/model_7.onnx", '{"student_acc": 0.55}')

    assert seen["path"] == "/quant/training/jobs/7/complete"
    assert seen["body"] == {
        "artifactUri": "/shared/models/model_7.onnx",
        "metricsJson": '{"student_acc": 0.55}',
    }


def test_fail_posts_expected_body_and_path() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return _ok(True)

    with _client(handler) as client:
        client.fail(7, "读取数据集失败：文件不存在")

    assert seen["path"] == "/quant/training/jobs/7/fail"
    assert seen["body"] == {"errorMsg": "读取数据集失败：文件不存在"}


def test_complete_error_envelope_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"code": 500, "msg": "db down", "data": None})

    with _client(handler) as client:
        with pytest.raises(TrainingApiError):
            client.complete(7, "/x", "{}")


# --------------------------------------------------------------------------- #
# URL 与归一化细节                                                              #
# --------------------------------------------------------------------------- #

def test_base_url_trailing_slash_stripped() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return _ok([])

    client = TrainingJobClient(
        BASE + "/",
        client=httpx.Client(transport=httpx.MockTransport(handler), base_url=BASE),
    )
    with client:
        client.pending()
    assert seen["url"] == f"{BASE}/quant/training/jobs/pending"


def test_normalize_job_passthrough_unknown_keys() -> None:
    raw = {"jobId": 1, "createTime": "2026-10-25 22:00:00", "extra": {"a": 1}}
    out = normalize_job(raw)
    assert out["job_id"] == 1
    assert out["createTime"] == "2026-10-25 22:00:00"  # 未登记别名原样保留
    assert out["extra"] == {"a": 1}
