# -*- coding: utf-8 -*-
"""命令行入口。

两种输出模式：
  summary（默认）—— 终端彩色摘要，面向人看
  md / json / yaml —— 结构化输出，面向管道和文件
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import sys

from ._version import __version__
from .assemble import Spec
from .core import clarify
from .render import to_json, to_markdown, to_yaml, to_yaml_doc

# ── ANSI 颜色 ─────────────────────────────────────────────────
class _C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    CYAN = "\033[36m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    RED = "\033[31m"
    MAGENTA = "\033[35m"
    BLUE = "\033[34m"


def _enable_windows_ansi() -> bool:
    """Windows 10+ 需要显式打开虚拟终端序列。"""
    if platform.system() != "Windows":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def supports_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("CLARIFY_FORCE_COLOR"):
        return True
    if not sys.stdout.isatty():
        return False
    return _enable_windows_ansi()


class Painter:
    """颜色开关集中在这里，方便测试时整体关掉。"""

    def __init__(self, enabled: bool):
        self.enabled = enabled

    def paint(self, text: str, *codes: str) -> str:
        if not self.enabled or not codes:
            return text
        return "".join(codes) + text + _C.RESET


def _score_bar(score: int, width: int = 20) -> str:
    filled = int(round(score / 100 * width))
    return "█" * filled + "░" * (width - filled)


def render_summary(spec: Spec, explain: bool = False, color: bool = True) -> str:
    """终端友好摘要。"""
    p = Painter(color)
    out: list[str] = []

    score = spec.clarity_score
    tone = _C.GREEN if score >= 80 else (_C.YELLOW if score >= 55 else _C.RED)
    out.append("")
    out.append(p.paint("  明言 · clarify-nl", _C.BOLD) +
               p.paint(f"  v{__version__}", _C.DIM))
    out.append("  " + p.paint(_score_bar(score), tone) +
               p.paint(f"  {score}/100", tone) +
               p.paint(f"   领域 {spec.domain}", _C.DIM))
    out.append("")

    out.append(p.paint("  原文", _C.DIM))
    for line in spec.original.strip().splitlines():
        out.append("    " + line)
    out.append("")

    if spec.cleaned and spec.cleaned != spec.original.strip():
        out.append(p.paint("  清洗", _C.DIM) + p.paint(
            f"  （删除 {len(spec.meta.get('removed_fillers') or [])} 个口水词）", _C.DIM))
        out.append("    " + p.paint(spec.cleaned, _C.CYAN))
        out.append("")

    out.append(p.paint("  要素", _C.DIM))
    rows = [
        ("动作", spec.action or "（未识别）"),
        ("对象", spec.obj or "（未识别）"),
        ("期限", "；".join(spec.times) or "（未指定）"),
        ("交付物", "；".join(spec.deliverables) or "（未指定）"),
    ]
    for key, value in rows:
        mark = p.paint("✓", _C.GREEN) if value and "（" not in value[:1] else p.paint("·", _C.YELLOW)
        out.append(f"    {mark} {key}：{value}")
    out.append("")

    if spec.open_questions:
        out.append(p.paint(f"  待确认 {len(spec.open_questions)} 项", _C.BOLD, _C.YELLOW))
        for i, q in enumerate(spec.open_questions, 1):
            tag = q.get("dimension") or q.get("kind")
            out.append(f"    {p.paint(str(i) + '.', _C.YELLOW)} "
                       f"{p.paint('[' + tag + ']', _C.MAGENTA)} {q['question']}")
            if q.get("suggestion"):
                out.append("       " + p.paint("参考：" + q["suggestion"], _C.DIM))
            if explain:
                out.append("       " + p.paint(
                    f"kind={q.get('kind')} priority={q.get('priority')}", _C.DIM))
        out.append("")

    out.append(p.paint("  专业表述", _C.DIM))
    for line in spec.refined.splitlines():
        out.append("    " + line)
    out.append("")

    out.append(p.paint("  提示：--format json|yaml|md 输出结构化结果，"
                       "--only prompt 只看给 AI 的提示词", _C.DIM))
    out.append("")
    return "\n".join(out)


def render_output(spec: Spec, fmt: str, only: str) -> str:
    if fmt == "json":
        data = spec.to_dict()
        if only in ("refined", "prompt", "spec"):
            key = {"refined": "refined", "prompt": "prompt"}.get(only)
            if key:
                data = {key: data[key], "meta": data["meta"]}
        return json.dumps(data, ensure_ascii=False, indent=2)
    if fmt == "yaml":
        return to_yaml_doc(spec)
    # md
    md = to_markdown(spec, show_prompt=only in ("all", "prompt"))
    if only == "refined":
        return spec.refined + "\n"
    if only == "prompt":
        return spec.prompt + "\n"
    if only == "spec":
        md = to_markdown(spec, show_prompt=False)
    return md


def _read_text(args) -> str:
    if args.file:
        with open(args.file, "r", encoding=args.encoding) as f:
            return f.read()
    if args.text:
        return " ".join(args.text)
    if not sys.stdin.isatty():
        try:
            data = sys.stdin.buffer.read()
        except (OSError, AttributeError, ValueError):
            # pytest 等环境会拦截 stdin，按"没有输入"处理
            return ""
        for enc in (args.encoding, "utf-8", "gbk"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace")
    return ""


def _emit(content: str, args) -> int:
    """统一出口：写文件或打到终端。"""
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(content if content.endswith("\n") else content + "\n")
        print(f"已写入 {args.out}")
    else:
        print(content)
    return 0


def split_items(text: str, mode: str) -> list[str]:
    """批量模式分条。blank 按空行分段（适合需求文档），line 逐行。"""
    if mode == "line":
        return [ln.strip() for ln in text.splitlines() if ln.strip()]
    blocks = re.split(r"\n\s*\n", text)
    return [b.strip() for b in blocks if b.strip()]


def run_batch(text: str, args) -> int:
    """批量模式：一份文档里有多条需求时，逐条给出规格。"""
    items = split_items(text, args.split)
    if not items:
        print("批量模式没有读到任何条目。", file=sys.stderr)
        return 2

    specs = [clarify(item, lang=args.lang) for item in items]

    if args.format == "json":
        content = json.dumps([s.to_dict() for s in specs],
                             ensure_ascii=False, indent=2)
    elif args.format == "yaml":
        content = to_yaml([s.to_dict() for s in specs]) + "\n"
    elif args.format == "md":
        blocks = []
        for i, s in enumerate(specs, 1):
            blocks.append(f"## 第 {i} 条\n\n" + to_markdown(s, show_prompt=False))
        content = f"# 批量结果（{len(specs)} 条）\n\n" + "\n\n---\n\n".join(blocks)
    else:
        ranked = sorted(enumerate(specs, 1), key=lambda x: x[1].clarity_score)
        lines = [f"共 {len(specs)} 条，按清晰度从低到高排列（越靠前越该先澄清）", ""]
        for idx, s in ranked:
            head = s.original.strip().replace("\n", " ")
            if len(head) > 26:
                head = head[:26] + "…"
            first = s.open_questions[0]["question"] if s.open_questions else "要素齐全"
            lines.append(f"{idx:>2}. [{s.clarity_score:>3}/100] {head}")
            lines.append(f"      {first}")
        content = "\n".join(lines)

    return _emit(content, args)


# 只拦这几类：它们让句子无法执行。missing_* 属于"缺信息"，
# 在文档里出现很正常，不适合当成 CI 失败条件。
_BLOCKING_KINDS = {"vague", "comparative", "pronoun", "unquantified"}


def run_check(text: str, args) -> int:
    """检查模式：逐行找模糊表达，发现就返回退出码 1。

    典型用法是在 CI 里检查提交信息或需求文档：
        git log -1 --pretty=%B | clarify --check
    """
    total = 0
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        spec = clarify(line, lang=args.lang)
        for q in spec.open_questions:
            if q["kind"] not in _BLOCKING_KINDS:
                continue
            total += 1
            term = f"『{q['term']}』" if q.get("term") else ""
            print(f"{lineno}: [{q['dimension']}] {term}{q['question']}")
            if q.get("suggestion"):
                print(f"    参考：{q['suggestion']}")

    if total == 0:
        print("未发现模糊表达。")
        return 0

    print(f"\n共 {total} 处需要澄清。补上具体数值或对象后重试。", file=sys.stderr)
    return 1


def run_suggest(text: str, args) -> int:
    """候选词发现：从语料里找出词典还没收录的可疑模糊词。"""
    from .discover import format_suggestions, suggest_terms

    items = suggest_terms(text, top=args.top, min_count=args.min_count)
    return _emit(format_suggestions(items, limit=args.top), args)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="clarify",
        description="把含糊的自然语言转成更准确、更专业的表述与结构化规格。",
        epilog="示例：clarify \"帮我搞个登录功能，要安全点\"",
    )
    ap.add_argument("text", nargs="*", help="待转换的文本（不传则读 stdin）")
    ap.add_argument("-f", "--file", help="从文件读取")
    ap.add_argument("-o", "--out", help="写入文件（默认输出到终端）")
    ap.add_argument("--format", default="summary",
                    choices=["summary", "md", "json", "yaml"],
                    help="输出格式，默认 summary")
    ap.add_argument("--only", default="all",
                    choices=["all", "refined", "prompt", "spec"],
                    help="只输出某一部分")
    ap.add_argument("--lang", default="auto", choices=["auto", "zh", "en"],
                    help="输出语言，auto 按输入内容判断")
    ap.add_argument("--encoding", default="utf-8", help="读取文件的编码")
    ap.add_argument("--explain", action="store_true", help="显示检测依据与优先级")
    ap.add_argument("--no-color", action="store_true", help="关闭彩色输出")
    ap.add_argument("--llm", action="store_true",
                    help="用大模型增强表述（需配置环境变量）")
    ap.add_argument("--batch", action="store_true",
                    help="批量模式：把输入拆成多条分别处理")
    ap.add_argument("--split", default="blank", choices=["blank", "line"],
                    help="批量分条方式：blank 按空行分段，line 逐行")
    ap.add_argument("--check", action="store_true",
                    help="检查模式：发现模糊表达时返回退出码 1（用于 CI）")
    ap.add_argument("--suggest-terms", action="store_true",
                    help="候选词发现：列出词典未收录的可疑模糊词")
    ap.add_argument("--top", type=int, default=20, help="候选词最多显示条数")
    ap.add_argument("--min-count", type=int, default=1,
                    help="候选词最少出现次数")
    ap.add_argument("-v", "--version", action="version",
                    version=f"clarify-nl {__version__}")
    return ap


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    args = build_parser().parse_args(argv)
    text = _read_text(args).strip()
    if not text:
        print("没有输入。用法：clarify \"你的需求\" 或 echo \"...\" | clarify",
              file=sys.stderr)
        return 2

    if args.suggest_terms:
        return run_suggest(text, args)
    if args.check:
        return run_check(text, args)
    if args.batch:
        return run_batch(text, args)

    spec = clarify(text, lang=args.lang)

    if args.llm:
        from .llm import enhance

        try:
            spec = enhance(spec, lang=args.lang)
        except Exception as e:  # 网络/配置问题不应让主流程崩掉
            print(f"[提示] LLM 增强失败，已退回规则结果：{e}", file=sys.stderr)

    if args.format == "summary":
        # --only 指定的片段优先，否则 summary 会把它们藏在整篇报告里
        if args.only == "prompt":
            content = spec.prompt
        elif args.only == "refined":
            content = spec.refined
        elif args.only == "spec":
            content = to_json(spec)
        else:
            content = render_summary(spec, explain=args.explain,
                                     color=not args.no_color)
    else:
        content = render_output(spec, args.format, args.only)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(content if content.endswith("\n") else content + "\n")
        print(f"已写入 {args.out}")
    else:
        print(content)
    return 0


def run() -> None:
    """console_scripts 入口。"""
    sys.exit(main())


if __name__ == "__main__":
    run()
