"""``python -m quant_desk.kkcore``：拉起私有内核服务（仅回环）。"""

from __future__ import annotations

import os

import uvicorn

from .app import create_core_app


def main() -> None:
    host = os.environ.get("QD_CORE_HOST", "127.0.0.1")
    port = int(os.environ.get("QD_CORE_PORT", "8791"))
    uvicorn.run(create_core_app(), host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
