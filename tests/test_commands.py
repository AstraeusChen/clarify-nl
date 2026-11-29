# -*- coding: utf-8 -*-
"""批量模式、检查模式、候选词发现的测试。"""

from clarify_nl.cli import main, split_items
from clarify_nl.core import clarify
from clarify_nl.discover import suggest_terms


# ── 分条 ──────────────────────────────────────────────────────
def test_split_by_blank_line():
    text = "第一条要求\n\n第二条要求\n\n\n第三条要求"
    assert split_items(text, "blank") == ["第一条要求", "第二条要求", "第三条要求"]


def test_split_by_line():
    text = "第一条\n第二条\n\n第三条"
    assert split_items(text, "line") == ["第一条", "第二条", "第三条"]


# ── 批量模式 ──────────────────────────────────────────────────
def test_batch_summary_counts(tmp_path, capsys):
    f = tmp_path / "req.md"
    f.write_text("帮我搞个登录功能，要安全点\n\n明天18点前完成接口，必须用JWT",
                 encoding="utf-8")
    code = main(["-f", str(f), "--batch"])
    assert code == 0
    out = capsys.readouterr().out
    assert "共 2 条" in out


def test_batch_sorted_by_clarity(tmp_path, capsys):
    """清晰度低的一定排在前面，方便先处理最该澄清的那条。"""
    f = tmp_path / "req.md"
    f.write_text("帮我搞个东西\n\n明天18点前完成登录接口，必须用JWT，"
                 "交付物为代码与文档，验收标准是三个场景通过", encoding="utf-8")
    code = main(["-f", str(f), "--batch"])
    assert code == 0
    out = capsys.readouterr().out
    vague_pos = out.find("帮我搞个东西")
    clear_pos = out.find("明天18点前")
    assert 0 < vague_pos < clear_pos


def test_batch_json(tmp_path, capsys):
    f = tmp_path / "req.md"
    f.write_text("帮我搞个登录功能\n\n写个周报", encoding="utf-8")
    code = main(["-f", str(f), "--batch", "--format", "json"])
    assert code == 0
    out = capsys.readouterr().out
    assert out.count('"original"') == 2


def test_batch_markdown(tmp_path, capsys):
    f = tmp_path / "req.md"
    f.write_text("帮我搞个登录功能\n\n写个周报", encoding="utf-8")
    code = main(["-f", str(f), "--batch", "--format", "md"])
    assert code == 0
    out = capsys.readouterr().out
    assert "第 1 条" in out and "第 2 条" in out


# ── 检查模式 ──────────────────────────────────────────────────
def test_check_passes_clear_text(capsys):
    code = main(["明天18点前完成登录接口，必须使用JWT", "--check"])
    assert code == 0
    assert "未发现" in capsys.readouterr().out


def test_check_fails_on_vague(capsys):
    code = main(["优化一下", "--check"])
    assert code == 1


def test_check_reports_line_number(capsys):
    code = main(["这一行没问题\n这一行要好看点", "--check"])
    assert code == 1
    out = capsys.readouterr().out
    assert out.startswith("2:")


def test_check_ignores_missing_info(capsys):
    """缺验收标准不算模糊表达，不该让 CI 失败。"""
    code = main(["实现登录功能", "--check"])
    assert code == 0


# ── 候选词发现 ────────────────────────────────────────────────
def test_discover_finds_unknown_terms():
    items = suggest_terms("图标要扁平些，边框要圆润点")
    terms = [c.term for c in items]
    assert "扁平" in terms
    assert "圆润" in terms


def test_discover_skips_known_terms():
    items = suggest_terms("要安全点")
    assert all(c.term != "安全" for c in items)


def test_discover_strips_lead_char():
    """候选词不能带着「要」这种句式引导字。"""
    items = suggest_terms("文案要简短些")
    assert all(not c.term.startswith("要") for c in items)


def test_discover_has_context():
    items = suggest_terms("整体布局要扁平些")
    assert items
    assert any(c.term in c.context for c in items)


def test_discover_counts():
    items = suggest_terms("要扁平些。还是太圆润，希望扁平些。")
    flat = [c for c in items if c.term == "扁平"]
    assert flat and flat[0].count >= 1


# ── 本轮修掉的词典问题 ────────────────────────────────────────
def test_export_is_not_deliverable():
    """「导出功能」里的导出是名词，不该被当成交付物线索。"""
    spec = clarify("给用户加个导出功能，要支持 Excel")
    assert spec.deliverables == []
    assert spec.action == "新增"
    assert spec.obj == "导出功能"


def test_decision_delegation_detected():
    """「你看着办」是最危险的一类模糊：把决策权丢回来。"""
    spec = clarify("别的你看着办")
    terms = [q["term"] for q in spec.open_questions]
    assert "你看着办" in terms or "看着办" in terms


def test_short_compact_soft_are_known():
    spec = clarify("文案要简短些，布局要紧凑点，配色要柔和点")
    dims = [q["dimension"] for q in spec.open_questions]
    assert "篇幅" in dims
    assert "密度" in dims
    assert "视觉" in dims
