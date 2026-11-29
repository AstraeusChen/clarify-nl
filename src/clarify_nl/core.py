# -*- coding: utf-8 -*-
"""核心流水线：归一化 → 抽取 → 检测 → 组装。

对外只暴露 clarify() 一个函数，方便被 CLI、MCP、其他程序共用。
"""

from __future__ import annotations

from .assemble import Spec, assemble
from .detect import detect
from .extract import extract
from .normalize import normalize


def detect_lang(text: str) -> str:
    """按字符构成判断主语言。

    含中文就按中文；纯拉丁字母才判英文。
    这样可以避免英文输入被套上中文模板，反之亦然。
    """
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    if cjk == 0 and latin > 0:
        return "en"
    return "zh"


def clarify(text: str, lang: str = "auto") -> Spec:
    """把一段自然语言转成规格。

    Args:
        text: 原始自然语言。可以为空字符串（会返回一份全是待确认的规格）。
        lang: 输出语言。auto 按输入内容自动判断，也可强制 zh / en。

    Returns:
        Spec 对象，含结构化字段、专业表述、给 AI 的提示词。
    """
    if lang == "auto":
        lang = detect_lang(text)
    if lang not in ("zh", "en"):
        raise ValueError("lang must be 'auto', 'zh' or 'en'")

    norm = normalize(text)
    ext = extract(norm)
    issues = detect(norm, ext, lang=lang)
    return assemble(norm, ext, issues, lang=lang)


def clarify_dict(text: str, lang: str = "auto") -> dict:
    """clarify() 的字典版本，便于直接 json.dumps。"""
    return clarify(text, lang=lang).to_dict()
