# -*- coding: utf-8 -*-
"""归一化测试：只验证"无损清理"，不涉及语义判断。"""

from clarify_nl.normalize import normalize, split_sentences, to_halfwidth


def test_halfwidth_conversion():
    # 只转数字和字母，中文标点保留原样
    assert to_halfwidth("１２３ＡＢＣ（测试）") == "123ABC（测试）"
    assert to_halfwidth("ａ　ｂ") == "a b"


def test_remove_fillers():
    n = normalize("帮我搞个登录功能")
    assert "帮我" not in n.cleaned
    assert "搞个登录功能" in n.cleaned
    assert "帮我" in n.removed


def test_remove_courtesy():
    n = normalize("辛苦了，帮我看一下这个报错")
    assert "辛苦" not in n.cleaned
    assert "报错" in n.cleaned


def test_keep_pronoun_for_detection():
    """指代词不能被静默删除——它是需要澄清的信号。"""
    n = normalize("这个功能要改一下")
    assert "这个" in n.cleaned


def test_split_sentences():
    parts = split_sentences("第一句。第二句！第三句？")
    assert len(parts) == 3
    assert parts[0].startswith("第一句")


def test_compress_ratio():
    n = normalize("麻烦你帮我搞一下这个")
    assert 0 < n.compressed_ratio <= 1.0


def test_empty_input():
    n = normalize("")
    assert n.cleaned == ""
    assert n.sentences == []
    assert n.compressed_ratio == 1.0


def test_repeated_punctuation_collapsed():
    n = normalize("好的，，，，开始")
    assert "，，" not in n.cleaned


def test_whitespace_squeezed():
    n = normalize("a   b\t c")
    assert "  " not in n.cleaned
