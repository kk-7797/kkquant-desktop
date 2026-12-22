"""fqgate 实盘发包开关（/api/trade-config 背后的运行时交易配置）。

守三条口径：
1. 开关值经 trade_config.json 落盘、可读回（UI 开关 → 重启后仍生效）；
2. 文件缺失/损坏按默认关处理，绝不因坏文件把引擎拉不起来；
3. allow_live 翻转后 _channel_enablement 立即反映（blocker_codes 增删
   ``allow_live_off``）——这是通道页「切通道」按钮能否点亮的依据。
"""
import json

from quant_desk.api.app import (
    _channel_enablement,
    _load_trade_config,
    _save_trade_config,
)


class _Settings:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        # api.channel_token / risk.dry_run 默认就绪，聚焦 allow_live 一个变量
        self.api = type("Api", (), {"channel_token": "tok"})()
        self.risk = type("Risk", (), {"dry_run": False})()


class _Cfg:
    allow_live = False


class _FqgateTrade:
    cfg = _Cfg()


def _fqgate_channel(pregate_status="ready"):
    return {"spec": {"code": "kktrade"}, "pregate": {"status": pregate_status},
            "contract_gate_enforced": True}


def test_save_then_load_roundtrip(tmp_path):
    settings = _Settings(tmp_path)
    _save_trade_config(settings, {"allow_live": True, "updated_at": 123.0})
    raw = json.loads((tmp_path / "trade_config.json").read_text(encoding="utf-8"))
    assert raw["allow_live"] is True
    assert _load_trade_config(settings)["allow_live"] is True


def test_missing_or_corrupt_file_defaults_off(tmp_path):
    settings = _Settings(tmp_path)
    assert _load_trade_config(settings) == {}
    (tmp_path / "trade_config.json").write_text("{not json", encoding="utf-8")
    assert _load_trade_config(settings) == {}


def test_enablement_reflects_allow_live_flip(tmp_path):
    settings = _Settings(tmp_path)
    fqgate_trade = _FqgateTrade()

    # 默认关：blocker 里有 allow_live_off
    off = _channel_enablement(settings, fqgate_trade, _fqgate_channel())
    assert "allow_live_off" in off["blocker_codes"]
    assert off["ready"] is False

    # 运行时翻转（与 POST /api/trade-config 相同动作）：blocker 立即消失
    fqgate_trade.cfg.allow_live = True
    _save_trade_config(settings, {"allow_live": True})
    on = _channel_enablement(settings, fqgate_trade, _fqgate_channel())
    assert "allow_live_off" not in on["blocker_codes"]
    assert on["ready"] is True
