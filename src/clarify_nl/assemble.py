# -*- coding: utf-8 -*-
"""组装输出：把抽取+检测的结果变成三份产物。

  spec    —— 机器可读的结构化规格
  refined —— 人可读的专业表述
  prompt  —— 给 AI 用的结构化提示词

三者同源，改一处口径三处一致。
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass, field

from ._version import __version__
from .detect import Issue
from .extract import Extracted
from .normalize import Normalized

# 领域 → 默认补充假设（只在对应要素缺失时启用）
_DOMAIN_HINTS = {
    "software": "沿用项目现有技术栈与代码风格",
    "data": "数据来源为已有数据集，不涉及额外采集",
    "writing": "语气与现有材料保持一致",
    "study": "面向课程要求，篇幅与格式遵循给定规范",
    "ops": "在现有环境内操作，不引入新的基础设施",
    "general": "按常规做法执行，遇到分歧以最小改动为准",
}

# 默认验收标准（当用户没给时用，并在假设里声明）
_DEFAULT_ACCEPTANCE = {
    "software": ["主流程可完整跑通", "异常输入有明确提示而非崩溃", "关键路径有最小验证"],
    "data": ["结论可复现", "口径与字段定义明确", "异常值处理有说明"],
    "writing": ["结构完整", "事实与数据有出处", "术语前后一致"],
    "study": ["覆盖题目全部要求", "关键步骤有推导", "结论明确"],
    "ops": ["操作可回滚", "变更前后状态可核对", "有失败处理方案"],
    "general": ["结果可验证", "边界情况有说明"],
}


_DEFAULT_ACCEPTANCE_EN = {
    "software": ["Main flow works end to end",
                 "Invalid input gets a clear message instead of a crash",
                 "Critical paths have at least one verification"],
    "data": ["Results are reproducible",
             "Field definitions and scope are explicit",
             "Outlier handling is documented"],
    "writing": ["Structure is complete",
                "Facts and figures are sourced",
                "Terminology is consistent"],
    "study": ["All requirements are covered",
              "Key steps are derived, not asserted",
              "Conclusion is explicit"],
    "ops": ["Change is reversible",
            "Before/after state is verifiable",
            "Failure handling is defined"],
    "general": ["Result is verifiable", "Edge cases are documented"],
}


@dataclass
class Spec:
    """结构化规格。字段顺序即输出顺序，便于人工 diff。"""

    original: str
    cleaned: str
    domain: str
    action: str | None
    obj: str | None
    must: list[str] = field(default_factory=list)
    must_not: list[str] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)
    times: list[str] = field(default_factory=list)
    quantities: list[str] = field(default_factory=list)
    deliverables: list[str] = field(default_factory=list)
    acceptance: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    open_questions: list[dict] = field(default_factory=list)
    refined: str = ""
    refined_body: str = ""
    prompt: str = ""
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "original": self.original,
            "cleaned": self.cleaned,
            "domain": self.domain,
            "action": self.action,
            "object": self.obj,
            "must": self.must,
            "must_not": self.must_not,
            "limits": self.limits,
            "deadline": self.times,
            "quantities": self.quantities,
            "deliverables": self.deliverables,
            "acceptance": self.acceptance,
            "assumptions": self.assumptions,
            "open_questions": self.open_questions,
            "refined": self.refined,
            "refined_body": self.refined_body,
            "prompt": self.prompt,
            "meta": self.meta,
        }

    @property
    def clarity_score(self) -> int:
        """0~100 的清晰度评分。只反映"要素齐全度"，不代表内容好坏。"""
        score = 100
        score -= min(40, 8 * len(self.open_questions))
        for missing in (not self.obj, not self.times, not self.acceptance,
                        not self.deliverables):
            if missing:
                score -= 5
        if self.assumptions:
            score -= 3
        return max(0, min(100, score))


def _goal(action: str | None, obj: str | None, fallback: str) -> str:
    """拼接「动作 + 对象」。

    中文直接连（实现登录功能），英文要空格（implement login）。
    早期版本统一用空字符串拼接，结果出现 "implementthe homepage"。
    """
    action = action or ""
    obj = obj or ""
    if not action:
        return obj or fallback
    if not obj:
        return action
    if action.isascii() and obj[:1].isascii():
        return action + " " + obj
    return action + obj


def _bullets(items: list[str], empty: str = "（未指定）") -> str:
    if not items:
        return empty
    return "\n".join(f"- {x}" for x in items)


def _numbered(items: list[dict], empty: str = "（无）",
              ref_prefix: str = "参考量纲：") -> str:
    if not items:
        return empty
    lines = []
    for i, q in enumerate(items, 1):
        line = f"{i}. {q['question']}"
        if q.get("suggestion"):
            line += f"\n   {ref_prefix}{q['suggestion']}"
        lines.append(line)
    return "\n".join(lines)


_DOMAIN_HINTS_EN = {
    "software": "Reuse the existing stack and code style",
    "data": "Use the existing dataset; no additional collection",
    "writing": "Match the tone of existing material",
    "study": "Follow the given course requirements and format",
    "ops": "Operate within the current environment; no new infrastructure",
    "general": "Follow convention; prefer the smallest change on disagreement",
}


def build_assumptions(ext: Extracted, lang: str = "zh") -> list[str]:
    """只针对"确实缺失"的要素给假设，不凭空补充业务判断。"""
    out: list[str] = []
    if lang == "en":
        if not ext.deliverables:
            out.append("Deliverables unspecified; defaulting to runnable output + brief usage notes")
        if not ext.acceptance:
            out.append("Acceptance criteria unspecified; using the defaults below")
        if not ext.times:
            out.append("No deadline given; assuming no hard cutoff")
        if ext.domain in _DOMAIN_HINTS_EN:
            out.append(_DOMAIN_HINTS_EN[ext.domain])
        return out

    if not ext.deliverables:
        out.append("交付物未指定，默认交付：可直接运行的产物 + 简明使用说明")
    if not ext.acceptance:
        out.append("验收标准未指定，按默认标准执行（见下方验收项）")
    if not ext.times:
        out.append("未给出期限，默认无硬性截止时间")
    if ext.domain in _DOMAIN_HINTS:
        out.append(_DOMAIN_HINTS[ext.domain])
    return out


def build_refined(spec: Spec, lang: str = "zh", include_questions: bool = True) -> str:
    """生成专业书面表述。

    include_questions=True 时带上待确认清单，这份可以直接复制给别人。
    False 用于报告正文，避免和报告里的独立小节重复。
    """
    goal = _goal(spec.action, spec.obj, spec.cleaned or spec.original)

    if lang == "en":
        lines = [f"Goal: {goal}."]
        if spec.must:
            lines.append("\nConstraints (mandatory):\n" + _bullets(spec.must))
        if spec.must_not:
            lines.append("\nOut of scope / forbidden:\n" + _bullets(spec.must_not))
        if spec.limits:
            lines.append("\nLimits:\n" + _bullets(spec.limits))
        if spec.times:
            lines.append("\nDeadline: " + "; ".join(spec.times))
        if spec.deliverables:
            lines.append("\nDeliverables:\n" + _bullets(spec.deliverables))
        lines.append("\nAcceptance criteria:\n" + _bullets(spec.acceptance))
        if include_questions and spec.open_questions:
            lines.append("\nOpen questions:\n"
                         + _numbered(spec.open_questions, "None.", "Reference: "))
        return "\n".join(lines)

    lines = [f"目标：{goal}。"]
    if spec.must:
        lines.append("\n约束（必须满足）：\n" + _bullets(spec.must))
    if spec.must_not:
        lines.append("\n禁止 / 不做：\n" + _bullets(spec.must_not))
    if spec.limits:
        lines.append("\n边界条件：\n" + _bullets(spec.limits))
    if spec.times:
        lines.append("\n期限：" + "；".join(spec.times))
    if spec.deliverables:
        lines.append("\n交付物：\n" + _bullets(spec.deliverables))
    lines.append("\n验收标准：\n" + _bullets(spec.acceptance))
    if spec.assumptions:
        lines.append("\n已做的假设（若不成立请纠正）：\n" + _bullets(spec.assumptions))
    if include_questions and spec.open_questions:
        lines.append("\n待确认事项：\n" + _numbered(spec.open_questions))
    return "\n".join(lines)


def build_prompt(spec: Spec, lang: str = "zh") -> str:
    """生成给 AI 的结构化提示词。

    重点是"把缺失显式化"：告诉模型哪些是已定、哪些是假设、哪些必须先问，
    这样模型不用猜，也不会自作主张。
    """
    goal = _goal(spec.action, spec.obj, spec.cleaned or spec.original)

    if lang == "en":
        parts = [
            "# Task",
            goal,
            "",
            "# Deadline",
            "; ".join(spec.times) or "Not specified.",
            "",
            "# Mandatory constraints",
            _bullets(spec.must, "None specified."),
            "",
            "# Forbidden / out of scope",
            _bullets(spec.must_not, "None specified."),
            "",
            "# Deliverables",
            _bullets(spec.deliverables),
            "",
            "# Acceptance criteria",
            _bullets(spec.acceptance),
            "",
            "# Working assumptions",
            _bullets(spec.assumptions, "None."),
            "",
            "# Must ask before proceeding",
            _numbered(spec.open_questions, "None.", "Reference: "),
            "",
            "# Rules",
            "- Do not silently guess. If an item above is unresolved and affects the outcome, ask first.",
            "- State any assumption you add, and keep changes minimal.",
            "- Return the result in a directly usable form.",
        ]
        return "\n".join(parts)

    parts = [
        "# 任务",
        goal,
        "",
        "# 期限",
        "；".join(spec.times) or "未指定。",
        "",
        "# 约束（必须满足）",
        _bullets(spec.must, "未指定。"),
        "",
        "# 禁止 / 不做",
        _bullets(spec.must_not, "未指定。"),
        "",
        "# 交付物",
        _bullets(spec.deliverables),
        "",
        "# 验收标准",
        _bullets(spec.acceptance),
        "",
        "# 已做的假设",
        _bullets(spec.assumptions, "无。"),
        "",
        "# 动手前必须先确认",
        _numbered(spec.open_questions, "无。"),
        "",
        "# 执行规则",
        "- 不要静默猜测。上面未定且影响结果的事项，先问再做。",
        "- 你自己新增的假设必须写出来，改动保持最小。",
        "- 产出要是可直接使用的结果，不要只给建议。",
    ]
    return "\n".join(parts)


def assemble(norm: Normalized, ext: Extracted, issues: list[Issue], lang: str = "zh") -> Spec:
    """汇总为最终 Spec。"""
    acceptance = list(ext.acceptance)
    if not acceptance:
        table = _DEFAULT_ACCEPTANCE_EN if lang == "en" else _DEFAULT_ACCEPTANCE
        acceptance = list(table.get(ext.domain, table["general"]))

    spec = Spec(
        original=norm.original,
        cleaned=norm.cleaned,
        domain=ext.domain,
        action=ext.action,
        obj=ext.obj,
        must=list(ext.must),
        must_not=list(ext.must_not),
        limits=list(ext.limits),
        times=list(ext.times),
        quantities=list(ext.quantities),
        deliverables=list(ext.deliverables),
        acceptance=acceptance,
        assumptions=build_assumptions(ext, lang=lang),
        open_questions=[it.to_dict() for it in issues],
    )
    spec.refined = build_refined(spec, lang=lang, include_questions=True)
    spec.refined_body = build_refined(spec, lang=lang, include_questions=False)
    spec.prompt = build_prompt(spec, lang=lang)
    spec.meta = {
        "generator": "clarify-nl",
        "version": __version__,
        "engine": "rules",
        "lang": lang,
        "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "compression_ratio": norm.compressed_ratio,
        "removed_fillers": norm.removed,
        "issue_count": len(issues),
        "clarity_score": spec.clarity_score,
        "domain_scores": ext.domain_scores,
    }
    return spec
