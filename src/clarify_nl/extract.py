# -*- coding: utf-8 -*-
"""要素抽取：从归一化文本里识别动作、对象、约束、交付物等结构。

这里刻意用可解释的规则，而不是模型：
  - 每一条抽取结果都能指出"依据是哪个词、在哪个位置"
  - 抽不出来就留空，不猜
因为下游要把"没抽到"变成澄清问题，猜出来的东西反而有害。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .lexicon import (
    ACCEPTANCE_HINTS,
    ACTION_MAP,
    DELIVERABLE_HINTS,
    DOMAIN_KEYWORDS,
    LIMIT_WORDS,
    MUST_NOT_WORDS,
    MUST_WORDS,
    NEGATIONS,
    ONLY_WORDS,
    QUANTITY_RE,
    TIME_PATTERNS,
)
from .normalize import Normalized

# 动作词按长度降序，保证"搞个"先于"搞"
_ACTIONS_BY_LEN = sorted(ACTION_MAP.items(), key=lambda kv: len(kv[0]), reverse=True)

# object 截断符：到这些符号就认为对象描述结束
_OBJ_STOP = set("，。！？；、,.!?;\n")

# object 首尾需要剥掉的虚词
_OBJ_TRIM = " 个的了着过把将给对"

# 把字句里常见的前置限定词，剥掉后才是真正的作用对象
_DET_PREFIXES = ("这个", "这批", "这些", "那些", "那个", "本次", "该", "此", "所有")

# 英文对象边界：连词和比较级/形容词之后就不是宾语了
_EN_BOUNDARY = (
    " and ", " but ", " then ", " so ", " because ", " while ", " instead of ",
    " nicer", " faster", " better", " cleaner", " simpler", " smaller",
    " bigger", " slower", " cheaper", " smarter",
)

_DOMAIN_ORDER = ["software", "data", "writing", "study", "ops", "general"]


@dataclass
class Extracted:
    """抽取结果。所有字段都可以为空——空本身就是信息。"""

    action: str | None = None
    action_raw: str | None = None
    action_pos: int = -1
    obj: str | None = None
    must: list[str] = field(default_factory=list)
    must_not: list[str] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)
    times: list[str] = field(default_factory=list)
    quantities: list[str] = field(default_factory=list)
    deliverables: list[str] = field(default_factory=list)
    acceptance: list[str] = field(default_factory=list)
    domain: str = "general"
    domain_scores: dict[str, int] = field(default_factory=dict)
    is_request: bool = False


def find_action(text: str) -> tuple[str | None, str | None, int]:
    """找最先出现的「正向动作」。

    两个关键约束：
      1. 否定语境里的动作不算主动作（「不能修改数据库」里的"修改"是约束，不是任务）
      2. 同一位置取最长的词（「搞个」优先于「搞」）
    """
    best: tuple[int, str, str] | None = None  # (pos, raw, mapped)
    lowered = text.lower()
    for raw, mapped in _ACTIONS_BY_LEN:
        needle = raw.lower()
        start = 0
        while True:
            pos = lowered.find(needle, start)
            if pos < 0:
                break
            prefix = text[max(0, pos - 6):pos].lower()
            if any(neg in prefix for neg in NEGATIONS):
                start = pos + 1
                continue
            if (best is None or pos < best[0]
                    or (pos == best[0] and len(raw) > len(best[1]))):
                best = (pos, raw, mapped)
            break
    if best is None:
        return None, None, -1
    return best[2], best[1], best[0]


# 去掉「交付物为」「验收标准是」这类引导语，只留实质内容
_HINT_TAIL_RE = re.compile(r"^[^：:为是]{0,6}[：:为是]\s*")


def _strip_hint(clause: str, hints: list[str]) -> str:
    """剥掉线索词前缀。剥完为空则退回原句，避免丢信息。"""
    lowered = clause.lower()
    for hint in sorted(hints, key=len, reverse=True):
        idx = lowered.find(hint.lower())
        if idx < 0:
            continue
        tail = clause[idx + len(hint):]
        cleaned = _HINT_TAIL_RE.sub("", tail).strip(" ，,。")
        if cleaned:
            return cleaned
    return clause


def extract_ba_object(text: str, action_pos: int) -> str | None:
    """抽取把字句的宾语：「把 X 动词」里的 X 是真正的作用对象。

    中文里宾语前置很常见（把代码优化一下 / 将报表导出），
    只从动作词往后找会完全抽空。
    """
    for keyword in ("把", "将"):
        idx = text.find(keyword)
        if idx < 0 or idx >= action_pos:
            continue
        segment = text[idx + 1:action_pos].strip()
        segment = segment.strip(_OBJ_TRIM)
        for prefix in _DET_PREFIXES:
            if segment.startswith(prefix) and len(segment) > len(prefix):
                segment = segment[len(prefix):]
                break
        if len(segment) >= 2:
            return segment
    return None


def extract_object(text: str, start: int) -> str | None:
    """从动作词之后截取对象短语。

    规则：一直取到标点为止，最多 30 字；剥掉首尾虚词和量词。
    英文没有标点断句，额外用连词和形容词截断
    （"make the homepage nicer and faster" 的对象是 "the homepage"）。
    """
    if start < 0:
        return None
    rest = text[start:]

    if rest[:1].isascii():
        low = rest.lower()
        cuts = [low.find(w) for w in _EN_BOUNDARY if low.find(w) >= 0]
        if cuts:
            rest = rest[:min(cuts)]

    buf = []
    for ch in rest:
        if ch in _OBJ_STOP:
            break
        buf.append(ch)
        if len(buf) >= 30:
            break
    obj = "".join(buf).strip()
    obj = obj.strip(_OBJ_TRIM)
    # 只剩连接词或太短，视为没抽到
    if len(obj) <= 1 or obj in {"什么", "东西", "事情", "那个"}:
        return None
    return obj


def find_times(text: str) -> list[str]:
    """抽取时间表达。

    多条规则可能命中同一片段（"明天18点前" 也会命中 "明天"），
    这里保留覆盖范围更大的那条，避免同义重复。
    """
    found: list[tuple[int, int, str]] = []
    for pattern, repl in TIME_PATTERNS:
        for m in re.finditer(pattern, text):
            try:
                converted = m.expand(repl)
            except (re.error, IndexError):
                converted = m.group(0)
            found.append((m.start(), m.end(), converted))

    out: list[str] = []
    for start, end, value in sorted(found, key=lambda x: (x[0], -(x[1] - x[0]))):
        covered = any(
            start >= s2 and end <= e2 and (e2 - s2) > (end - start)
            for s2, e2, _ in found
        )
        if covered:
            continue
        if value not in out:
            out.append(value)
    return out


def find_quantities(text: str) -> list[str]:
    out: list[str] = []
    for m in QUANTITY_RE.finditer(text):
        value = m.group(0).strip()
        if value not in out:
            out.append(value)
    return out


def _hit(segment: str, words: list[str]) -> str | None:
    for w in words:
        if w.lower() in segment.lower():
            return w
    return None


def classify_domain(text: str) -> tuple[str, dict[str, int]]:
    """按关键词命中数判断领域，平局时按固定顺序取前者。"""
    scores: dict[str, int] = {}
    lowered = text.lower()
    for domain, words in DOMAIN_KEYWORDS.items():
        n = sum(1 for w in words if w.lower() in lowered)
        if n:
            scores[domain] = n
    if not scores:
        return "general", {}
    best = max(scores.values())
    for domain in _DOMAIN_ORDER:
        if scores.get(domain) == best:
            return domain, scores
    return "general", scores


def extract(norm: Normalized) -> Extracted:
    """对归一化结果做要素抽取。"""
    text = norm.cleaned
    out = Extracted()

    action, raw, pos = find_action(text)
    out.action = action
    out.action_raw = raw
    out.action_pos = pos
    if action:
        # 把字句的宾语在动词前面，优先用它
        out.obj = (extract_ba_object(text, pos)
                   or extract_object(text, pos + len(raw or "")))

    segments = norm.sentences or ([text] if text else [])
    # 一句里可能同时含"必须…，不能…"，按逗号再切一层，否则只能归到一类
    clauses: list[str] = []
    for seg in segments:
        parts = [p.strip() for p in re.split(r"[，,]", seg)]
        clauses.extend([p for p in parts if p])
    for seg in clauses:
        key = _hit(seg, MUST_NOT_WORDS)
        if key:
            out.must_not.append(seg)
            continue
        key = _hit(seg, MUST_WORDS) or _hit(seg, ONLY_WORDS)
        if key:
            out.must.append(seg)
            continue
        if _hit(seg, LIMIT_WORDS):
            out.limits.append(seg)
            continue
        if _hit(seg, ACCEPTANCE_HINTS):
            out.acceptance.append(_strip_hint(seg, ACCEPTANCE_HINTS))
            continue
        if _hit(seg, DELIVERABLE_HINTS):
            out.deliverables.append(_strip_hint(seg, DELIVERABLE_HINTS))

    out.times = find_times(text)
    out.quantities = find_quantities(text)
    out.domain, out.domain_scores = classify_domain(text)
    out.is_request = bool(action) or any(
        k in text for k in ("帮我", "请", "想要", "需要", "希望")
    )
    return out
