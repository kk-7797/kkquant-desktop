"""pytest 全局配置。

Windows 上 asyncio 默认使用 ProactorEventLoop，它在受限网络 / 虚拟网卡环境里创建
self-pipe 的 socketpair 会失败（实测 `[WinError 10051]`），表现为所有 async fixture 在
setup 阶段直接 error、业务断言一条都跑不到。这里统一改用 SelectorEventLoop，它不依赖
socketpair，测试因此可稳定运行。

只影响测试进程，不改变引擎运行时的行为。
"""

import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
