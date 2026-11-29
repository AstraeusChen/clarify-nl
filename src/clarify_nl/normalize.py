# -*- coding: utf-8 -*-
"""文本归一化：把口头表达整理成可分析的形式。

这一步只做"无损清理"——删除不承载信息的口水词、统一字符，
不改变原意，也不做任何解释性改写。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .lexicon import COURTESY, FILLERS, PRONOUNS

# 全角 → 半角：只转换数字、字母、空格。
# 中文标点（，。！？：；（））保持原样——改标点会改变断句和语气，
# 而断句本身是后面切句、识别约束的依据。
_HALFWIDTH = {}
for _code in range(0xFF10, 0xFF1A):   # ０-９
    _HALFWIDTH[_code] = _code - 0xFEE0
for _code in range(0xFF21, 0xFF3B):   # Ａ-Ｚ
    _HALFWIDTH[_code] = _code - 0xFEE0
for _code in range(0xFF41, 0xFF5B):   # ａ-ｚ
    _HALFWIDTH[_code] = _code - 0xFEE0
_HALFWIDTH[0x3000] = 0x20             # 全角空格

_WS_RE = re.compile(r"[ \t\u00A0]+")
_MULTI_PUNCT_RE = re.compile(r"([，。！？；、,.!?;])\1+")
_SENT_SPLIT_RE = re.compile(r"[。！？；\n]+|(?<=[.!?;])\s+")


@dataclass
class Normalized:
    """归一化结果。"""

    original: str
    cleaned: str
    sentences: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    @property
    def compressed_ratio(self) -> float:
        """清洗后长度占原文的比例，用来判断原文有多啰嗦。"""
        if not self.original:
            return 1.0
        return round(len(self.cleaned) / len(self.original), 3)


def to_halfwidth(text: str) -> str:
    """全角数字/字母/空格转半角（中文标点不动）。"""
    return text.translate(_HALFWIDTH)


def split_sentences(text: str) -> list[str]:
    """按句末标点和换行切句，过滤空句。"""
    parts = [p.strip() for p in _SENT_SPLIT_RE.split(text)]
    return [p for p in parts if p]


def _strip_terms(text: str, terms: list[str], keep_if_pronoun: bool = True) -> tuple[str, list[str]]:
    """删除给定词表中的词。

    长词优先，避免「麻烦你」被「麻烦」先吃掉一半。
    指代词默认保留——它是需要澄清的信号，不能被静默删除。
    """
    removed: list[str] = []
    pronouns = set(PRONOUNS) if keep_if_pronoun else set()
    for term in sorted(terms, key=len, reverse=True):
        if term in pronouns:
            continue
        if term in text:
            removed.append(term)
            text = text.replace(term, "")
    return text, removed


def normalize(text: str) -> Normalized:
    """执行归一化。

    步骤：全角转半角 → 去客套 → 去口水词 → 压缩空白 → 收敛重复标点 → 切句
    """
    original = text or ""
    work = to_halfwidth(original).strip()

    work, rm1 = _strip_terms(work, COURTESY)
    work, rm2 = _strip_terms(work, FILLERS)

    work = _WS_RE.sub(" ", work)
    work = _MULTI_PUNCT_RE.sub(r"\1", work)
    # 删除词造成的"，，"或句首标点
    work = re.sub(r"^[，。！？；、,.!?;\s]+", "", work)
    work = re.sub(r"[，,]\s*[，,]", "，", work)
    work = work.strip(" ，,")

    return Normalized(
        original=original,
        cleaned=work,
        sentences=split_sentences(work),
        removed=rm1 + rm2,
    )
