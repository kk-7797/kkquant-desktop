"""Web 工作台后端：REST + WS，同时挂载 guling-trader 的 relay 端点。"""
from .app import create_app

__all__ = ["create_app"]
