# -*- coding: utf-8 -*-
"""歧义检测：找出这句话"没法直接执行"的地方。

判断标准只有一条：**能不能验收**。
说不清验收标准的表述，无论多礼貌，对执行方都是负债。
"""

from __future__ import annotations

from dataclasses import dataclass

from .extract import Extracted
from .lexicon import (
    COMPARATIVE_TERMS,
    DIMENSION_PRIORITY,
    PRONOUNS,
    VAGUE_TERMS,
)
from .normalize import Normalized

# 单字模糊词的后接字黑名单：避免「快递」「好像」「大家」被当成模糊表述
_SINGLE_CHAR_GUARD = {
    "快": set("递乐餐捷照门车充退取消讯播"),
    "好": set("像处友奇汉运评"),
    "急": set("救诊性"),
    "大": set("家量概学约"),
    "小": set("时区心学组结"),
}

# 需要期限的动作：交付类没时间点，基本无法排期
_DELIVERY_ACTIONS = {"实现", "编写", "修复", "部署", "设计", "优化", "验证", "重构"}


@dataclass
class Issue:
    """一个需要澄清的点。"""

    kind: str
    term: str
    dimension: str
    question: str
    suggestion: str = ""
    priority: int = 50
    pos: int = -1

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "term": self.term,
            "dimension": self.dimension,
            "question": self.question,
            "suggestion": self.suggestion,
            "priority": self.priority,
        }


def _masked_find(text: str, term: str, occupied: list[bool]) -> list[int]:
    """在未被占用的位置上查找 term，返回起始位置列表。"""
    hits: list[int] = []
    start = 0
    lowered = text.lower()
    needle = term.lower()
    while True:
        i = lowered.find(needle, start)
        if i < 0:
            break
        span = range(i, i + len(needle))
        if any(occupied[k] for k in span if k < len(occupied)):
            start = i + 1
            continue
        # 单字词做上下文保护
        guard = _SINGLE_CHAR_GUARD.get(term)
        if guard and len(term) == 1:
            nxt = text[i + 1] if i + 1 < len(text) else ""
            if nxt in guard:
                start = i + 1
                continue
        for k in span:
            if k < len(occupied):
                occupied[k] = True
        hits.append(i)
        start = i + len(needle)
    return hits


def detect_vague(norm: Normalized) -> list[Issue]:
    """最长匹配扫描模糊词，长词占用位置后短词不再重复命中。"""
    text = norm.cleaned
    occupied = [False] * len(text)
    issues: list[Issue] = []

    for term in sorted(VAGUE_TERMS, key=len, reverse=True):
        dimension, question, example = VAGUE_TERMS[term]
        for pos in _masked_find(text, term, occupied):
            issues.append(
                Issue(
                    kind="vague",
                    term=term,
                    dimension=dimension,
                    question=question,
                    suggestion=example,
                    priority=DIMENSION_PRIORITY.get(dimension, 50),
                    pos=pos,
                )
            )
    return issues


def detect_comparative(norm: Normalized, ext: Extracted,
                       lang: str = "zh") -> list[Issue]:
    """有比较级但没有量化基准，如「更快」而没说快到多少。"""
    if ext.quantities:
        return []
    text = norm.cleaned
    occupied = [False] * len(text)
    issues: list[Issue] = []
    for term in sorted(COMPARATIVE_TERMS, key=len, reverse=True):
        for pos in _masked_find(text, term, occupied):
            if lang == "en":
                question = f"Relative to what baseline is '{term}'? Current vs target?"
                suggestion = "e.g. currently 1.2s, target 300ms"
            else:
                question = f"『{term}』是相对什么基准？现在多少、期望多少？"
                suggestion = "如 当前 1.2s，目标 300ms"
            issues.append(
                Issue(
                    kind="comparative",
                    term=term,
                    dimension="改进目标",
                    question=question,
                    suggestion=suggestion,
                    priority=DIMENSION_PRIORITY["改进目标"],
                    pos=pos,
                )
            )
    return issues


def detect_pronoun(norm: Normalized, lang: str = "zh") -> list[Issue]:
    """指代不明：『这个』『那个』『它』在跨轮对话里没有稳定所指。"""
    text = norm.cleaned
    hits: list[str] = []
    occupied = [False] * len(text)
    for term in sorted(PRONOUNS, key=len, reverse=True):
        if _masked_find(text, term, occupied):
            hits.append(term)
    if not hits:
        return []
    if lang == "en":
        question = f"What does '{hits[0]}' refer to? Please use the full noun."
        suggestion = "Replace the pronoun with the concrete object name"
    else:
        question = f"『{hits[0]}』具体指什么？请补出完整名词。"
        suggestion = "把指代词替换成具体的对象名"
    return [
        Issue(
            kind="pronoun",
            term="、".join(hits[:4]),
            dimension="指代",
            question=question,
            suggestion=suggestion,
            priority=95,
        )
    ]


def detect_missing(norm: Normalized, ext: Extracted,
                   has_time_issue: bool = False,
                   has_pronoun: bool = False,
                   lang: str = "zh") -> list[Issue]:
    """结构性缺失：没有验收标准、没有期限、没有明确对象。

    has_time_issue=True 表示前面已经从模糊词里问过时效了，
    这里就不再重复问一遍「截止时间」。
    has_pronoun=True 同理——已经问过「这个指什么」，不必再问「对象是什么」。
    """
    issues: list[Issue] = []
    if not ext.is_request:
        return issues

    if not ext.acceptance:
        if lang == "en":
            question = "What counts as done? Give verifiable acceptance criteria."
            suggestion = "e.g. main flow works, 3 error cases handled, API < 500ms"
        else:
            question = "这件事做到什么程度算完成？请给出可验证的判定条件。"
            suggestion = "如 主流程可跑通 + 3 类异常有提示 + 接口返回 < 500ms"
        issues.append(
            Issue(
                kind="missing_acceptance",
                term="",
                dimension="验收标准",
                question=question,
                suggestion=suggestion,
                priority=DIMENSION_PRIORITY["质量"],
            )
        )

    if not ext.times and not has_time_issue and (ext.action in _DELIVERY_ACTIONS):
        issues.append(
            Issue(
                kind="missing_deadline",
                term="",
                dimension="时效",
                question=("What is the hard deadline?"
                          if lang == "en" else "交付截止时间是什么时候？"),
                suggestion=("e.g. before 2026-11-30 18:00"
                            if lang == "en" else "如 11 月 30 日 18:00 前"),
                priority=DIMENSION_PRIORITY["时效"],
            )
        )

    if not ext.obj and not has_pronoun:
        issues.append(
            Issue(
                kind="missing_object",
                term="",
                dimension="对象",
                question=("What exactly is the object to work on?"
                          if lang == "en" else "要处理的具体对象是什么？"),
                suggestion=("e.g. login endpoint / order list page / Q3 sales report"
                            if lang == "en" else "如 登录接口 / 订单列表页 / 季度销售报表"),
                priority=92,
            )
        )
    return issues


def detect(norm: Normalized, ext: Extracted, lang: str = "zh") -> list[Issue]:
    """汇总所有检测项，按优先级降序、同分保持发现顺序。"""
    issues: list[Issue] = []
    issues.extend(detect_vague(norm))
    issues.extend(detect_comparative(norm, ext, lang=lang))
    pronoun_issues = detect_pronoun(norm, lang=lang)
    issues.extend(pronoun_issues)
    has_time_issue = any(i.dimension == "时效" for i in issues)
    issues.extend(detect_missing(norm, ext, has_time_issue=has_time_issue,
                                 has_pronoun=bool(pronoun_issues), lang=lang))

    # 同一 (kind, term) 只保留一条
    seen: set[tuple[str, str]] = set()
    unique: list[Issue] = []
    for it in issues:
        key = (it.kind, it.term)
        if key in seen:
            continue
        seen.add(key)
        unique.append(it)

    unique.sort(key=lambda x: -x.priority)
    return unique
