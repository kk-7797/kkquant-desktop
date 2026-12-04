"""构建指纹（版权哨兵）。

为什么需要一串固定常量：LICENSE / README 里的署名最先被删，源码与运行产物里的字符串
不会被人随手改。这串同时出现在：

* 源码（本文件）
* 引擎进程 stderr / 日志（启动时打一次，见 ``api.app`` 的 health 与 ``log_startup_fingerprint``）
* ``GET /api/health`` 的 ``build_fp`` 字段（客户端每次探活都会带回来）

台账与比对方法见 ``docs/ip-watch/FINGERPRINTS.md``。
"""

BUILD_FINGERPRINT = "KKQ-FP-3F7A91C8-2026"
BUILD_FINGERPRINT_ENGINE = "KKQ-FP-ENGINE-3F7A2026"


def log_startup_fingerprint(logger: object = None) -> None:
    """启动时打一次，保证字符串存在于进程内存与日志文件里。

    不做成模块级 ``print``：引擎以 ``--reload`` / 多 worker 运行时会被刷屏。
    """
    line = f"[KK] build {BUILD_FINGERPRINT} {BUILD_FINGERPRINT_ENGINE}"
    if logger is not None and hasattr(logger, "info"):
        logger.info(line)  # type: ignore[union-attr]
    else:
        print(line, flush=True)
