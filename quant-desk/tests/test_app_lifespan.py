"""lifespan 结构守卫。

2026-11-28 打包实测踩过：`_warm_market_route` 被插到 `@asynccontextmanager` 和
`lifespan` 之间，装饰器套到了预热函数上，`asyncio.create_task()` 收到的是
AsyncGeneratorContextManager，引擎启动直接崩（/api/health 永远不响应）。
"""
from __future__ import annotations

import asyncio
import inspect

from quant_desk.api import app as app_mod


def test_warm_market_route_is_plain_coroutine():
    """预热函数必须是普通协程，不能被 @asynccontextmanager 套走。"""
    assert asyncio.iscoroutinefunction(app_mod._warm_market_route)
    assert not inspect.isasyncgenfunction(app_mod._warm_market_route)


def test_lifespan_is_async_generator():
    """lifespan 必须保持 FastAPI 要的异步生成器形态（@asynccontextmanager 只包一层）。"""
    assert inspect.isasyncgenfunction(inspect.unwrap(app_mod.lifespan))
