"""QuantDesk：把 Octop(AI) + FQGate(行情) + guling-trader(执行) 编成一台量化交易客户端。

分层约定（不要跨层调用）：

    Layer 5  交互   Octop              —— 独立进程，通过 MCP 调用本工程
    Layer 4  编排   quant_desk         —— 本工程：mcp_server / risk / backtest / api
    Layer 3  数据   FQGate             —— 本机 127.0.0.1:17281（其本身也是 MCP Server）
    Layer 3  执行   guling-trader      —— 经本工程内嵌 relay 反向接入

唯一契约源：guling-trader 的 ``contract.py`` v2 信封。本工程不重新定义信封语义，
只做搬运与风控前置——见 ``clients/trader.py``。
"""

__version__ = "0.1.0"
