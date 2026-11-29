# -*- coding: utf-8 -*-
"""MCP 适配层（stdio 传输，零依赖手写 JSON-RPC）。

让 Claude Code / Cursor 这类客户端可以直接调用：
  - clarify         把一段话转成规格 + 专业表述
  - clarify_prompt  只取"给 AI 的提示词"，用于直接自用

启动：
  python -m clarify_nl.mcp_server

客户端配置示例（Claude Code / Cursor 的 mcpServers）：
  {
    "mcpServers": {
      "clarify-nl": {
        "command": "python",
        "args": ["-m", "clarify_nl.mcp_server"]
      }
    }
  }

注意：stdout 只能输出协议消息，所有日志必须走 stderr，否则会污染协议流。
"""

from __future__ import annotations

import json
import sys
import traceback

from ._version import __version__
from .core import clarify
from .render import to_markdown

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "clarify-nl"

_TOOL_CLARIFY = {
    "name": "clarify",
    "description": (
        "把含糊的自然语言需求转成精确、可执行的规格。"
        "返回结构化要素、需要澄清的问题、以及专业书面的改写结果。"
        "当用户的指令含糊（如『优化一下』『做得好看点』）时，先用它把要求问清楚。"
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "text": {
                "type": "string",
                "description": "用户原始的自然语言表述",
            },
            "lang": {
                "type": "string",
                "enum": ["auto", "zh", "en"],
                "default": "auto",
                "description": "输出语言，auto 按输入内容判断",
            },
            "format": {
                "type": "string",
                "enum": ["markdown", "json", "refined"],
                "default": "markdown",
                "description": "返回格式：markdown 报告 / json 结构化 / refined 仅专业表述",
            },
        },
        "required": ["text"],
    },
}

_TOOL_PROMPT = {
    "name": "clarify_prompt",
    "description": (
        "把含糊的需求转成一条结构化提示词，可直接作为后续任务的输入。"
        "适合在真正动手前先固定目标、约束和验收标准。"
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "用户原始的自然语言表述"},
            "lang": {"type": "string", "enum": ["auto", "zh", "en"], "default": "auto"},
        },
        "required": ["text"],
    },
}

_TOOLS = [_TOOL_CLARIFY, _TOOL_PROMPT]


def _text_result(text: str, is_error: bool = False) -> dict:
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


def _call_tool(name: str, arguments: dict) -> dict:
    text = (arguments or {}).get("text", "")
    lang = (arguments or {}).get("lang") or "auto"
    if not isinstance(text, str) or not text.strip():
        return _text_result("错误：text 不能为空。", is_error=True)
    if lang not in ("auto", "zh", "en"):
        lang = "auto"

    spec = clarify(text, lang=lang)

    if name == "clarify_prompt":
        return _text_result(spec.prompt)

    fmt = (arguments or {}).get("format") or "markdown"
    if fmt == "json":
        return _text_result(json.dumps(spec.to_dict(), ensure_ascii=False, indent=2))
    if fmt == "refined":
        return _text_result(spec.refined)
    return _text_result(to_markdown(spec))


def handle_request(msg: dict) -> dict | None:
    """处理一条 JSON-RPC 消息；通知类消息返回 None（不回复）。"""
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    # 通知（无 id）不需要响应
    is_notification = "id" not in msg

    def ok(result):
        return None if is_notification else {
            "jsonrpc": "2.0", "id": msg_id, "result": result,
        }

    def err(code: int, message: str):
        return None if is_notification else {
            "jsonrpc": "2.0", "id": msg_id,
            "error": {"code": code, "message": message},
        }

    if method == "initialize":
        return ok({
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "version": __version__},
        })

    if method in ("notifications/initialized", "initialized"):
        return None

    if method == "ping":
        return ok({})

    if method == "tools/list":
        return ok({"tools": _TOOLS})

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if name not in {t["name"] for t in _TOOLS}:
            return err(-32602, f"未知工具: {name}")
        try:
            return ok(_call_tool(name, arguments))
        except Exception as e:
            print(f"[clarify-nl] tool error: {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            return ok(_text_result(f"内部错误：{e}", is_error=True))

    if method in ("prompts/list", "resources/list"):
        key = "prompts" if method.startswith("prompts") else "resources"
        return ok({key: []})

    return err(-32601, f"不支持的方法: {method}")


def serve(stdin=None, stdout=None) -> None:
    inp = stdin or sys.stdin
    out = stdout or sys.stdout
    for line in inp:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            print(f"[clarify-nl] 无法解析的消息: {line[:120]}", file=sys.stderr)
            continue

        try:
            resp = handle_request(msg)
        except Exception as e:
            print(f"[clarify-nl] 处理异常: {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            resp = {
                "jsonrpc": "2.0",
                "id": msg.get("id"),
                "error": {"code": -32603, "message": str(e)},
            }

        if resp is not None:
            out.write(json.dumps(resp, ensure_ascii=False) + "\n")
            out.flush()


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(f"[clarify-nl] MCP server v{__version__} 已启动（stdio）", file=sys.stderr)
    serve()


if __name__ == "__main__":
    main()
