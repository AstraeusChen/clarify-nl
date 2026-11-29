# -*- coding: utf-8 -*-
"""MCP 适配层测试：验证 JSON-RPC 握手与工具调用。"""

import json

from clarify_nl.mcp_server import handle_request, serve

INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                   "clientInfo": {"name": "test", "version": "0"}}}


def test_initialize():
    resp = handle_request(INIT)
    assert resp["jsonrpc"] == "2.0"
    assert resp["id"] == 1
    assert resp["result"]["protocolVersion"]
    assert resp["result"]["serverInfo"]["name"] == "clarify-nl"
    assert "tools" in resp["result"]["capabilities"]


def test_initialized_notification_no_response():
    msg = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    assert handle_request(msg) is None


def test_ping():
    resp = handle_request({"jsonrpc": "2.0", "id": 2, "method": "ping"})
    assert resp["result"] == {}


def test_tools_list():
    resp = handle_request({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    tools = resp["result"]["tools"]
    names = {t["name"] for t in tools}
    assert names == {"clarify", "clarify_prompt"}
    for t in tools:
        assert "inputSchema" in t
        assert t["inputSchema"]["required"] == ["text"]


def test_tools_call_clarify_markdown():
    resp = handle_request({
        "jsonrpc": "2.0", "id": 4, "method": "tools/call",
        "params": {"name": "clarify",
                   "arguments": {"text": "帮我搞个登录功能，要安全点"}},
    })
    content = resp["result"]["content"][0]
    assert content["type"] == "text"
    assert "待确认" in content["text"]
    assert resp["result"]["isError"] is False


def test_tools_call_clarify_json():
    resp = handle_request({
        "jsonrpc": "2.0", "id": 5, "method": "tools/call",
        "params": {"name": "clarify",
                   "arguments": {"text": "优化一下", "format": "json"}},
    })
    payload = json.loads(resp["result"]["content"][0]["text"])
    assert payload["original"] == "优化一下"


def test_tools_call_prompt_tool():
    resp = handle_request({
        "jsonrpc": "2.0", "id": 6, "method": "tools/call",
        "params": {"name": "clarify_prompt",
                   "arguments": {"text": "写个周报"}},
    })
    text = resp["result"]["content"][0]["text"]
    assert "# 任务" in text


def test_tools_call_empty_text_is_error():
    resp = handle_request({
        "jsonrpc": "2.0", "id": 7, "method": "tools/call",
        "params": {"name": "clarify", "arguments": {"text": "  "}},
    })
    assert resp["result"]["isError"] is True


def test_unknown_tool():
    resp = handle_request({
        "jsonrpc": "2.0", "id": 8, "method": "tools/call",
        "params": {"name": "nope", "arguments": {}},
    })
    assert resp["error"]["code"] == -32602


def test_unknown_method():
    resp = handle_request({"jsonrpc": "2.0", "id": 9, "method": "foo/bar"})
    assert resp["error"]["code"] == -32601


def test_serve_over_stream():
    """用两行协议消息验证 stdio 循环。"""
    import io

    lines = [
        json.dumps(INIT) + "\n",
        json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n",
        json.dumps({"jsonrpc": "2.0", "id": 99, "method": "tools/list"}) + "\n",
    ]
    out = io.StringIO()
    serve(io.StringIO("".join(lines)), out)
    responses = [json.loads(x) for x in out.getvalue().strip().splitlines()]
    assert len(responses) == 2  # 通知不产生响应
    assert responses[0]["id"] == 1
    assert responses[1]["id"] == 99
