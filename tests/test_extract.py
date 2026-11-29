# -*- coding: utf-8 -*-
"""要素抽取测试。"""

from clarify_nl.extract import (
    classify_domain,
    extract,
    extract_object,
    find_action,
    find_quantities,
    find_times,
)
from clarify_nl.normalize import normalize


def _ext(text):
    return extract(normalize(text))


def test_find_action_prefers_longest():
    action, raw, pos = find_action("帮我搞个登录功能")
    assert action == "实现"
    assert raw == "搞个"
    assert pos == 2


def test_find_action_english():
    action, raw, _ = find_action("please implement a login endpoint")
    assert action == "implement"


def test_no_action_returns_none():
    action, raw, pos = find_action("今天天气不错")
    assert action is None and raw is None and pos == -1


def test_extract_object():
    assert extract_object("搞个登录功能，要安全点", 2) == "登录功能"
    assert extract_object("修复订单列表页的排序问题", 2).startswith("订单列表页")


def test_object_trims_measure_word():
    obj = extract_object("做个报表", 2)
    assert obj == "报表"


def test_ba_construction_object():
    """把字句：宾语在动词前面，不能只往动作词后面找。"""
    e = _ext("把这批销售数据整理一下")
    assert e.action == "整理"
    assert e.obj == "销售数据"


def test_ba_construction_jian():
    e = _ext("将这个接口的响应时间优化到 300 毫秒")
    assert e.obj
    assert "接口" in e.obj


def test_times():
    assert "明天" in find_times("明天下午给我")
    assert any("工作日" in t for t in find_times("3 个工作日内完成"))
    assert any("天内" in t for t in find_times("7天内交付"))


def test_quantities():
    qs = find_quantities("返回 3 条记录，耗时不超过 500 毫秒")
    assert any("3" in q for q in qs)
    assert any("500" in q for q in qs)


def test_domain_software():
    domain, scores = classify_domain("实现登录接口，连数据库，加缓存")
    assert domain == "software"
    assert scores["software"] >= 3


def test_domain_writing():
    domain, _ = classify_domain("帮我润色这篇文章的措辞")
    assert domain == "writing"


def test_domain_general_when_no_keyword():
    domain, scores = classify_domain("随便聊聊")
    assert domain == "general"
    assert scores == {}


def test_must_and_forbidden():
    e = _ext("必须包含错误码说明，不能改动数据库结构")
    assert any("错误码" in s for s in e.must)
    assert any("数据库" in s for s in e.must_not)


def test_acceptance_detected():
    e = _ext("验收标准是主流程能跑通")
    assert e.acceptance


def test_is_request_flag():
    assert _ext("帮我写个函数").is_request
    assert not _ext("今天天气不错").is_request
