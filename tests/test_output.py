# -*- coding: utf-8 -*-
"""组装与渲染测试：确认三份产物同源、格式可解析。"""

import json

from clarify_nl.cli import main
from clarify_nl.core import clarify, clarify_dict
from clarify_nl.render import to_json, to_markdown, to_yaml_doc

SAMPLE = "帮我搞个登录功能，要安全点"


def test_refined_has_structure():
    spec = clarify(SAMPLE)
    assert "目标" in spec.refined
    assert "验收标准" in spec.refined
    assert "待确认" in spec.refined


def test_prompt_is_executable_spec():
    spec = clarify(SAMPLE)
    assert "# 任务" in spec.prompt
    assert "# 期限" in spec.prompt
    assert "# 验收标准" in spec.prompt
    assert "# 执行规则" in spec.prompt
    assert "不要静默猜测" in spec.prompt


def test_prompt_carries_deadline():
    """期限是执行的关键输入，不能只留在 refined 里。"""
    spec = clarify("明天18点前完成登录接口，必须用JWT")
    assert "明天18点前" in spec.prompt
    assert "明天18点前" in spec.refined


def test_english_output():
    spec = clarify(SAMPLE, lang="en")
    assert "Goal" in spec.refined
    assert "# Task" in spec.prompt
    assert spec.meta["lang"] == "en"


def test_auto_detect_language():
    assert clarify("帮我写个函数").meta["lang"] == "zh"
    assert clarify("make the homepage nicer").meta["lang"] == "en"


def test_english_goal_has_space():
    """英文动作与对象拼接必须有空格，不能出现 implementthe。"""
    spec = clarify("implement login endpoint")
    assert "implement login" in spec.refined
    assert "implementthe" not in spec.refined


def test_english_object_stops_at_adjective():
    spec = clarify("make the homepage nicer and faster")
    assert spec.obj == "the homepage"


def test_assumptions_when_missing():
    spec = clarify(SAMPLE)
    assert spec.assumptions
    assert any("交付物" in a or "验收" in a for a in spec.assumptions)


def test_default_acceptance_filled():
    spec = clarify("帮我搞个登录功能")
    assert spec.acceptance
    assert isinstance(spec.acceptance, list)


def test_clarity_score_bounds():
    for text in ["", "搞个东西", SAMPLE,
                 "明天18点前完成登录接口，必须用JWT，不能改数据库；验收标准：三个场景全通过"]:
        spec = clarify(text)
        assert 0 <= spec.clarity_score <= 100


def test_clear_request_scores_higher():
    vague = clarify("帮我搞个东西，快点")
    clear = clarify(
        "明天18点前完成登录接口，必须使用JWT，不能修改数据库表结构，"
        "交付物为接口代码与文档，验收标准是三个登录场景全部通过"
    )
    assert clear.clarity_score > vague.clarity_score


def test_json_roundtrip():
    data = json.loads(to_json(clarify(SAMPLE)))
    assert data["original"] == SAMPLE
    assert data["meta"]["generator"] == "clarify-nl"
    assert isinstance(data["open_questions"], list)


def test_yaml_output_contains_keys():
    doc = to_yaml_doc(clarify(SAMPLE))
    assert "original:" in doc
    assert "open_questions:" in doc
    assert doc.count("\n") > 5


def test_markdown_has_sections():
    md = to_markdown(clarify(SAMPLE))
    for section in ("# 明言", "## 原始表述", "## 专业表述", "## 待确认", "## 给 AI 的提示词"):
        assert section in md


def test_clarify_dict():
    d = clarify_dict(SAMPLE)
    assert d["action"] == "实现"


def test_cli_json(capsys):
    code = main([SAMPLE, "--format", "json"])
    assert code == 0
    out = capsys.readouterr().out
    assert '"original"' in out


def test_cli_summary(capsys):
    code = main([SAMPLE, "--no-color"])
    assert code == 0
    out = capsys.readouterr().out
    assert "待确认" in out


def test_cli_only_prompt(capsys):
    code = main([SAMPLE, "--only", "prompt"])
    assert code == 0
    out = capsys.readouterr().out
    assert "# 任务" in out


def test_cli_empty_input(capsys):
    code = main([])
    assert code == 2


def test_cli_writes_file(tmp_path, capsys):
    target = tmp_path / "spec.md"
    code = main([SAMPLE, "--format", "md", "-o", str(target)])
    assert code == 0
    assert target.exists()
    assert "专业表述" in target.read_text(encoding="utf-8")
