# -*- coding: utf-8 -*-
"""渲染：把 Spec 输出成 JSON / YAML / Markdown。

YAML 用手写 dumper，避免为一个输出格式引入 PyYAML 依赖——
本项目的卖点之一是"零依赖也能跑"。
"""

from __future__ import annotations

import json

from .assemble import Spec

_YAML_SPECIAL = set(":#\n\t\"'{}[],&*!|>%@`")


def _yaml_scalar(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if text == "":
        return '""'
    needs_quote = (
        any(ch in _YAML_SPECIAL for ch in text)
        or text.strip() != text
        or text.lower() in {"yes", "no", "true", "false", "null", "on", "off"}
    )
    if needs_quote:
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        escaped = escaped.replace("\n", "\\n")
        return f'"{escaped}"'
    return text


def to_yaml(obj, indent: int = 0) -> str:
    """只支持 dict / list / 标量，够本项目用。"""
    pad = "  " * indent
    if isinstance(obj, dict):
        if not obj:
            return pad + "{}"
        lines = []
        for key, value in obj.items():
            if isinstance(value, (dict, list)) and value:
                lines.append(f"{pad}{key}:")
                lines.append(to_yaml(value, indent + 1))
            else:
                lines.append(f"{pad}{key}: {to_yaml(value, 0).lstrip()}")
        return "\n".join(lines)
    if isinstance(obj, list):
        if not obj:
            return pad + "[]"
        lines = []
        for item in obj:
            if isinstance(item, dict):
                entries = list(item.items())
                if not entries:
                    lines.append(f"{pad}- {{}}")
                    continue
                first_key, first_val = entries[0]
                lines.append(f"{pad}- {first_key}: {_yaml_scalar(first_val)}")
                for key, value in entries[1:]:
                    if isinstance(value, (dict, list)) and value:
                        lines.append(f"{pad}  {key}:")
                        lines.append(to_yaml(value, indent + 2))
                    else:
                        lines.append(f"{pad}  {key}: {_yaml_scalar(value)}")
            elif isinstance(item, (dict, list)):
                lines.append(f"{pad}-")
                lines.append(to_yaml(item, indent + 1))
            else:
                lines.append(f"{pad}- {_yaml_scalar(item)}")
        return "\n".join(lines)
    return pad + _yaml_scalar(obj)


def to_json(spec: Spec) -> str:
    return json.dumps(spec.to_dict(), ensure_ascii=False, indent=2)


def to_yaml_doc(spec: Spec) -> str:
    return to_yaml(spec.to_dict()) + "\n"


def to_markdown(spec: Spec, show_prompt: bool = True) -> str:
    """人读报告：先看差异，再看结论，最后看给 AI 的提示词。"""
    d = spec.to_dict()
    lines: list[str] = []

    lines.append("# 明言 · 表达规格\n")
    lines.append(f"> 清晰度评分 **{spec.clarity_score}/100**　"
                 f"领域 **{d['domain']}**　"
                 f"待确认 **{len(d['open_questions'])}** 项\n")

    lines.append("## 原始表述\n")
    lines.append(f"> {spec.original.strip()}\n")

    if spec.cleaned and spec.cleaned != spec.original.strip():
        lines.append("## 清洗后\n")
        lines.append(f"> {spec.cleaned}\n")
        removed = d["meta"].get("removed_fillers") or []
        if removed:
            lines.append(f"删除的口水词：{'、'.join(removed)}\n")

    lines.append("## 结构化要素\n")
    lines.append("| 字段 | 内容 |")
    lines.append("|---|---|")
    lines.append(f"| 动作 | {d['action'] or '（未识别）'} |")
    lines.append(f"| 对象 | {d['object'] or '（未识别）'} |")
    lines.append(f"| 期限 | {'；'.join(d['deadline']) or '（未指定）'} |")
    lines.append(f"| 交付物 | {'；'.join(d['deliverables']) or '（未指定）'} |")
    lines.append(f"| 必须满足 | {'；'.join(d['must']) or '（未指定）'} |")
    lines.append(f"| 禁止 | {'；'.join(d['must_not']) or '（未指定）'} |")
    lines.append("")

    lines.append("## 专业表述\n")
    # 用不含待确认的版本——待确认在下面单独成节，避免重复
    lines.append((spec.refined_body or spec.refined) + "\n")

    if d["open_questions"]:
        lines.append("## 待确认\n")
        for i, q in enumerate(d["open_questions"], 1):
            tag = q.get("dimension") or q.get("kind")
            lines.append(f"{i}. **[{tag}]** {q['question']}")
            if q.get("suggestion"):
                lines.append(f"   - 参考量纲：{q['suggestion']}")
        lines.append("")

    if show_prompt:
        lines.append("## 给 AI 的提示词\n")
        lines.append("```text")
        lines.append(spec.prompt)
        lines.append("```")
        lines.append("")

    return "\n".join(lines)
