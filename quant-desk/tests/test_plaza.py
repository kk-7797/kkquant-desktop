"""策略广场服务测试：官方模板 + 社区发布、标签过滤、下载量计数。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.strategy.plaza import PlazaService
from quant_desk.strategy.templates import TEMPLATES


@pytest.fixture
def plaza(tmp_path: Path):
    svc = PlazaService(tmp_path / "plaza.db")
    yield svc
    svc.close()


def test_list_includes_official_templates_by_default(plaza: PlazaService):
    items = plaza.list()
    official = [i for i in items if i.source == "official"]
    assert len(official) == len(TEMPLATES)
    assert all(i.author == "official" for i in official)


def test_list_filter_by_source_community(plaza: PlazaService):
    plaza.publish("社区策略A", "描述", "code A", "alice", ["趋势"], "解释")
    community = plaza.list(source="community")
    assert len(community) == 1
    assert community[0].source == "community"

    official = plaza.list(source="official")
    assert all(i.source == "official" for i in official)


def test_publish_and_get_roundtrip(plaza: PlazaService):
    item = plaza.publish("社区策略B", "一段描述", "class S: pass", "bob",
                         ["动量", "短线"], "模板解释")
    assert item is not None
    assert item.author == "bob"
    assert item.tags == ["动量", "短线"]
    assert item.downloads == 0

    fetched = plaza.get(item.id)
    assert fetched is not None
    assert fetched.name == "社区策略B"
    assert fetched.tags == ["动量", "短线"]


def test_tag_filter_applies_to_community(plaza: PlazaService):
    plaza.publish("趋势策略", "", "c1", "a", ["趋势"], "")
    plaza.publish("反转策略", "", "c2", "b", ["反转"], "")
    filtered = plaza.list(source="community", tag="趋势")
    assert len(filtered) == 1
    assert filtered[0].name == "趋势策略"


def test_increment_download_only_for_community(plaza: PlazaService):
    item = plaza.publish("可下载策略", "", "c", "a", [], "")
    plaza.increment_download(item.id)
    plaza.increment_download(item.id)
    assert plaza.get(item.id).downloads == 2

    # 官方条目不落地数据库，增量不报错也不计数
    official = next(i for i in plaza.list(source="official"))
    plaza.increment_download(official.id)
    assert plaza.get(official.id).downloads == 0


def test_get_unknown_strategy_returns_none(plaza: PlazaService):
    assert plaza.get("plaza-not-exist") is None
    assert plaza.get("official-not-a-template") is None


def test_to_dict_contains_all_fields(plaza: PlazaService):
    item = plaza.publish("字典策略", "描述", "code", "carol", ["x"], "解释")
    data = item.to_dict()
    for key in ("id", "name", "description", "code", "author", "tags",
                "source", "created_at", "downloads", "explanation"):
        assert key in data
    assert data["author"] == "carol"
    assert data["dataRequirements"] is None


def test_publish_roundtrips_data_requirements(plaza: PlazaService):
    manifest = {
        "schemaVersion": 1, "required": ["bar.daily", "limit.pool"],
        "optional": [], "historyBars": 120, "adjust": "none",
        "alignment": "close", "decisionTime": "close",
        "crossSection": False, "pointInTime": False,
        "universe": {"kind": "list", "symbols": ["600519"]},
        "inferred": False,
    }
    item = plaza.publish("涨停策略", "", "code", "dave", [], "解释",
                         data_requirements=manifest)
    fetched = plaza.get(item.id)
    assert fetched is not None
    assert fetched.data_requirements == manifest
    assert fetched.to_dict()["dataRequirements"]["required"][-1] == "limit.pool"
