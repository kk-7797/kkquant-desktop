"""PyInstaller 入口：拉起私有内核服务（S3 / B3）。

``python -m quant_desk.kkcore`` 用的是包相对导入，直接拿 ``__main__.py`` 当脚本
会丢失包上下文；这里只做一层稳定的入口转发。
"""

from __future__ import annotations

from quant_desk.kkcore.__main__ import main

if __name__ == "__main__":
    main()
