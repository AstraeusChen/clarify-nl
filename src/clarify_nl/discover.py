# -*- coding: utf-8 -*-
"""候选模糊词发现：从文本里找出「词典还没收录、但看起来像模糊表达」的词。

为什么需要这个：
    词典是手写的，永远追不上真实语料。与其等人想到一个词再补，
    不如从语料里反推——凡是出现在「要X一点」「比较X」「尽量X」这类
    结构里的词，大概率就是下一个该收录的模糊词。

这不是自动扩充词典。自动生成的追问质量很差（问不对维度、给不出量纲），
所以这里只负责「发现候选」，收录与否由人判断。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .lexicon import ACTION_MAP, FILLERS, PRONOUNS, VAGUE_TERMS

# 模糊词高频出现的句式。捕获组 1 是候选词。
_PATTERNS = [
    r"要([\u4e00-\u9fa5]{2,4})(?:一点|点儿|一些)",
    r"要(?:更|再)([\u4e00-\u9fa5]{2,4})",
    r"([\u4e00-\u9fa5]{2,4})(?:一点|点儿|一些)",
    r"(?:比较|稍微|尽量|尽可能)([\u4e00-\u9fa5]{2,4})",
    r"(?:做得|写得|弄成|改得)([\u4e00-\u9fa5]{2,4})",
    r"(?:更加|更|再)([\u4e00-\u9fa5]{2,4})",
    r"(?:提高|提升|增强)([\u4e00-\u9fa5]{2,4})",
    # 「要X点」「要X些」「X些」也是高频模糊句式（要柔和点 / 要扁平些）
    r"(?:要|得|应该|希望)([\u4e00-\u9fa5]{2,3})点",
    r"(?:要|得|应该|希望)([\u4e00-\u9fa5]{2,3})些",
    r"([\u4e00-\u9fa5]{2,3})些",
]

# 明显不是模糊词的高频词
_STOP_TERMS = {
    "这个", "那个", "这些", "那些", "什么", "怎么", "这样", "那样",
    "一下", "一点", "一些", "时候", "东西", "事情", "问题", "地方",
    "我们", "你们", "他们", "自己", "大家", "现在", "以后", "之前",
    "一下下", "点儿", "这里", "那里", "哪里", "为啥", "如何",
}

# 以这些字结尾的多半是动词短语，不当作形容词类模糊词
_VERB_SUFFIX = set("了过着完成好掉到起开来去做写改")

# 以这些字开头的多半是被句式吃进来的虚词（"要简短"里的"要"）
_LEAD_CHARS = set("要得应希比更再很挺太真该能可否")

_CJK_RE = re.compile(r"^[\u4e00-\u9fa5]{2,4}$")


@dataclass
class Candidate:
    term: str
    count: int
    context: str

    def to_dict(self) -> dict:
        return {"term": self.term, "count": self.count, "context": self.context}


def _is_known(term: str) -> bool:
    """已经被词典覆盖的词不再作为候选。"""
    if term in VAGUE_TERMS:
        return True
    if term in ACTION_MAP:
        return True
    if term in FILLERS or term in PRONOUNS:
        return True
    # 词典里以该词为前缀的（如候选"安全"，词典有"安全"）
    for known in VAGUE_TERMS:
        if term == known or known.startswith(term) or term.startswith(known):
            return True
    return False


def _is_valid(term: str) -> bool:
    if not _CJK_RE.match(term):
        return False
    if term in _STOP_TERMS:
        return False
    if term[-1] in _VERB_SUFFIX:
        return False
    if term[0] in _LEAD_CHARS:
        return False
    if _is_known(term):
        return False
    return True


def suggest_terms(text: str, top: int = 20, min_count: int = 1) -> list[Candidate]:
    """扫描文本，返回按出现次数降序排列的候选词。

    Args:
        text: 任意中文文本（需求文档、聊天记录、issue 正文都行）。
        top: 最多返回多少个候选。
        min_count: 出现次数门槛，语料大时可以调到 2 以上。
    """
    counts: dict[str, int] = {}
    contexts: dict[str, str] = {}

    for pattern in _PATTERNS:
        for m in re.finditer(pattern, text):
            term = m.group(1).strip()
            if not _is_valid(term):
                continue
            counts[term] = counts.get(term, 0) + 1
            if term not in contexts:
                start = max(0, m.start() - 10)
                end = min(len(text), m.end() + 10)
                contexts[term] = re.sub(r"\s+", " ", text[start:end]).strip()

    items = [
        Candidate(term=t, count=c, context=contexts.get(t, ""))
        for t, c in counts.items()
        if c >= min_count
    ]
    items.sort(key=lambda x: (-x.count, x.term))
    return items[:top]


def format_suggestions(items: list[Candidate], limit: int = 20) -> str:
    """把候选词渲染成可直接粘进 lexicon.py 的提示格式。"""
    if not items:
        return "没有发现新的候选词。当前词典已覆盖这段文本里的模糊表达。"

    lines = [f"发现 {len(items)} 个候选词（词典未收录，按出现次数排序）：", ""]
    for i, item in enumerate(items[:limit], 1):
        lines.append(f"{i}. {item.term}  ×{item.count}")
        if item.context:
            lines.append(f"   上下文：…{item.context}…")
    lines.append("")
    lines.append("把这些词补进 lexicon.py 的 VAGUE_TERMS 时，每条需要三样东西：")
    lines.append('    "词": ("维度", "追问句", "可衡量的参考量纲")')
    lines.append("追问必须落到能验收的维度上，否则就是『请说具体点』这种废话。")
    return "\n".join(lines)
