"""私有内核服务（S3 / B3）：``create_core_app`` 供进程内启动与测试复用。"""

from .app import CORE_VERSION, create_core_app

__all__ = ["CORE_VERSION", "create_core_app"]
