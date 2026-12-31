"""Web 工作台后端：REST + WS，行情走 kkdate、下单走 kktrade。"""
from .app import create_app

__all__ = ["create_app"]
