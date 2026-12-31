"""QuantDesk：把 Octop(AI) + kkdate(行情) + kktrade(执行) 编成一台量化交易客户端。

分层约定（不要跨层调用）：

    Layer 5  交互   Octop              —— 独立进程，通过 MCP 调用本工程
    Layer 4  编排   quant_desk         —— 本工程：mcp_server / risk / backtest / api
    Layer 3  数据   kkdate             —— 本机 127.0.0.1:8787（唯一行情来源）
    Layer 3  执行   kktrade            —— 本机 127.0.0.1:17800（唯一实盘下单通道）

执行回执沿用 contract v2 信封。本工程不重新定义信封语义，
只做搬运与风控前置——见 ``clients/trader.py``。
"""

__version__ = "0.1.0"
