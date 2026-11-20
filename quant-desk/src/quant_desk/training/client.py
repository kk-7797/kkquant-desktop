"""kk-quant-strategy 模型训练任务接口的 Python 客户端。

对应 Java 侧 ``ModelTrainingJobController``（``/quant/training/jobs``）：

    GET  /pending          取待训练任务（含 dataset_uri）
    POST /{jobId}/claim    领取（PENDING → RUNNING；非 PENDING 返回业务失败）
    POST /{jobId}/complete 成功回调（artifact_uri + metrics_json）
    POST /{jobId}/fail     失败回调（error_msg）

响应统一为 R 信封 ``{code, msg, data}``（见 kk-common ``R.java``，默认 Jackson
无命名策略，字段为 camelCase）：``code == 200`` 为成功。``claim`` 的「任务已被
领取/状态非 PENDING」表现为业务失败码 400（``msg = "claim-failed"``），按协议
返回 ``False`` 而非抛异常——这是 worker 幂等重跑的接缝。

本模块只依赖 httpx（quant-desk 核心依赖），不依赖 torch，可在最小环境使用。
"""

from __future__ import annotations

import httpx

#: R 信封成功码（R.SUCCESS_CODE）
SUCCESS_CODE = 200
#: R.fail 业务失败码（R.FAIL_CODE）：claim 竞争失败时使用
FAIL_CODE = 400

#: job 字段别名：camelCase（Java 默认）与 snake_case 双兼容，统一归一为 snake_case
_JOB_KEY_ALIASES = {
    "jobId": "job_id", "job_id": "job_id",
    "modelId": "model_id", "model_id": "model_id",
    "featureDef": "feature_def", "feature_def": "feature_def",
    "datasetWindow": "dataset_window", "dataset_window": "dataset_window",
    "datasetUri": "dataset_uri", "dataset_uri": "dataset_uri",
    "artifactUri": "artifact_uri", "artifact_uri": "artifact_uri",
    "metricsJson": "metrics_json", "metrics_json": "metrics_json",
    "errorMsg": "error_msg", "error_msg": "error_msg",
    "status": "status",
}

_BASE_PATH = "/quant/training/jobs"


class TrainingApiError(RuntimeError):
    """训练任务接口调用失败（网络错误、非 JSON 响应或非预期状态码）。"""

    def __init__(self, message: str, *, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


def normalize_job(raw: dict) -> dict:
    """把接口返回的 job 字典归一为 snake_case 键（camelCase 输入双兼容）。"""
    return {_JOB_KEY_ALIASES.get(k, k): v for k, v in raw.items()}


class TrainingJobClient:
    """``/quant/training/jobs`` 同步客户端（worker 轮询循环为同步模型）。

    Parameters
    ----------
    base_url:
        服务基址，如 ``http://127.0.0.1:8190``（尾部斜杠自动去除）。
    token:
        可选 Bearer token（Sa-Token 网关鉴权场景）。
    timeout:
        单次请求超时（秒）。
    client:
        可选注入的 ``httpx.Client``（测试可用 ``httpx.MockTransport`` 构造）。
        注入时其 ``base_url``/``timeout``/``headers`` 由调用方负责。
    """

    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        timeout: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._client = client or httpx.Client(
            base_url=self._base,
            timeout=timeout,
            headers={"Authorization": f"Bearer {token}"} if token else {},
        )

    # ------------------------------------------------------------------ #
    # 生命周期                                                             #
    # ------------------------------------------------------------------ #

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "TrainingJobClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ #
    # 接口                                                                 #
    # ------------------------------------------------------------------ #

    def pending(self) -> list[dict]:
        """取待训练任务列表（PENDING，按创建时间升序）。"""
        resp = self._client.get(f"{_BASE_PATH}/pending")
        data = self._unwrap(resp)
        return [normalize_job(job) for job in (data or [])]

    def claim(self, job_id: int | str) -> bool:
        """领取任务。返回 ``True``=领取成功；``False``=已被领取/状态非 PENDING。

        服务端错误（5xx/网络）抛 :class:`TrainingApiError`，交由上层决定重试或回调失败。
        """
        resp = self._client.post(f"{_BASE_PATH}/{job_id}/claim")
        code, msg = self._read_envelope(resp)
        if code == SUCCESS_CODE:
            return True
        if code == FAIL_CODE:
            # R.fail("claim-failed")：竞争失败，按协议返回 False
            return False
        raise TrainingApiError(
            f"claim 失败：HTTP {resp.status_code} code={code} msg={msg}", code=code
        )

    def complete(self, job_id: int | str, artifact_uri: str, metrics_json: str) -> None:
        """训练成功回调：回写产物路径与指标 JSON（字符串），模型置 TRAINED。"""
        resp = self._client.post(
            f"{_BASE_PATH}/{job_id}/complete",
            json={"artifactUri": artifact_uri, "metricsJson": metrics_json},
        )
        self._unwrap(resp)

    def fail(self, job_id: int | str, error_msg: str) -> None:
        """训练失败回调：记录失败原因，模型回退 DRAFT。"""
        resp = self._client.post(
            f"{_BASE_PATH}/{job_id}/fail",
            json={"errorMsg": error_msg},
        )
        self._unwrap(resp)

    # ------------------------------------------------------------------ #
    # 内部                                                                 #
    # ------------------------------------------------------------------ #

    def _unwrap(self, resp: httpx.Response):
        """解析 R 信封并校验成功码，返回 ``data``；失败抛 :class:`TrainingApiError`。"""
        code, msg = self._read_envelope(resp)
        if code != SUCCESS_CODE:
            raise TrainingApiError(
                f"接口返回非成功：HTTP {resp.status_code} code={code} msg={msg}", code=code
            )
        try:
            return resp.json().get("data")
        except ValueError:  # pragma: no cover - _read_envelope 已保证是 JSON
            raise TrainingApiError(f"响应非 JSON：{resp.text[:200]}") from None

    @staticmethod
    def _read_envelope(resp: httpx.Response) -> tuple[int | None, str | None]:
        """读取 R 信封的 (code, msg)；响应非 JSON 或缺少 code 时抛错。"""
        try:
            body = resp.json()
        except ValueError as exc:
            raise TrainingApiError(
                f"响应非 JSON：HTTP {resp.status_code} {resp.text[:200]}"
            ) from exc
        if not isinstance(body, dict) or "code" not in body:
            raise TrainingApiError(f"响应缺少 R 信封：{str(body)[:200]}")
        return body.get("code"), body.get("msg")
