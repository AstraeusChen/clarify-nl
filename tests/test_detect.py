# -*- coding: utf-8 -*-
"""歧义检测测试。重点验证"不该报的不报，该报的不漏"。"""

from clarify_nl.core import clarify
from clarify_nl.detect import detect
from clarify_nl.extract import extract
from clarify_nl.normalize import normalize


def _issues(text):
    n = normalize(text)
    e = extract(n)
    return detect(n, e)


def _terms(text, kind=None):
    return [i.term for i in _issues(text) if kind is None or i.kind == kind]


def _kinds(text):
    return {i.kind for i in _issues(text)}


def test_vague_term_detected():
    terms = _terms("帮我搞个登录功能，要安全点", kind="vague")
    assert "安全" in terms


def test_longest_match_wins():
    """『快点做完』应整体命中，而不是只报『快点』再报『快』。"""
    terms = _terms("快点做完这个", kind="vague")
    assert "快点做完" in terms
    assert "快" not in terms


def test_single_char_guard():
    """『快递』『好像』不该被当成模糊表述。"""
    assert "快" not in _terms("快递到了吗", kind="vague")
    assert "好" not in _terms("好像有点问题", kind="vague")


def test_comparative_without_baseline():
    assert "comparative" in _kinds("这个要更快")


def test_comparative_suppressed_by_number():
    """给了具体数值就不该再追问基准。"""
    assert "comparative" not in _kinds("现在 1.2 秒，要压到 300 毫秒")


def test_pronoun_detected():
    assert "pronoun" in _kinds("这个再优化一下")


def test_missing_acceptance():
    kinds = _kinds("帮我搞个登录功能")
    assert "missing_acceptance" in kinds


def test_missing_deadline():
    kinds = _kinds("帮我搞个登录功能")
    assert "missing_deadline" in kinds


def test_deadline_present_not_reported():
    kinds = _kinds("明天之前帮我搞个登录功能")
    assert "missing_deadline" not in kinds


def test_missing_object():
    kinds = _kinds("优化一下")
    assert "missing_object" in kinds


def test_priority_sorted_desc():
    issues = _issues("帮我搞个登录功能，要安全点")
    prios = [i.priority for i in issues]
    assert prios == sorted(prios, reverse=True)
    assert len(issues) >= 3


def test_no_duplicate_same_term():
    issues = _issues("要安全，必须安全，安全第一")
    safe = [i for i in issues if i.term == "安全"]
    assert len(safe) == 1


def test_issue_to_dict_has_required_keys():
    for issue in _issues("要快一点，这个改一下"):
        d = issue.to_dict()
        assert set(d) == {"kind", "term", "dimension", "question",
                          "suggestion", "priority"}


def test_empty_text_does_not_crash():
    issues = _issues("")
    assert isinstance(issues, list)


def test_clarify_end_to_end():
    spec = clarify("帮我搞个登录功能，要安全点")
    assert spec.action == "实现"
    assert spec.obj and "登录" in spec.obj
    assert spec.open_questions
    assert 0 <= spec.clarity_score <= 100
