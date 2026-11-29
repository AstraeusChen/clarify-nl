# -*- coding: utf-8 -*-
"""可选的 LLM 增强。

只在用户显式要求（--llm）时才调用，且只做"改写与补全"，
不改动规则引擎已经确定的结构化字段（must / must_not / times 等），
避免模型把用户明确说过的话改掉。

兼容任何 OpenAI 格式的 /chat/completions 服务
（OpenAI、DeepSeek、通义、Kimi、本地 Ollama、vLLM 等）。
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from .assemble import Spec

_DEFAULT_BASE = "https://api.openai.com/v1"
_DEFAULT_MODEL = "gpt-4o-mini"

_API_KEY_ENVS = (
    "CLARIFY_LLM_API_KEY",
    "OPENAI_API_KEY",
    "DEEPSEEK_API_KEY",
    "DASHSCOPE_API_KEY",
    "MOONSHOT_API_KEY",
)


def load_config() -> dict:
    """从环境变量读取配置。不落盘、不写日志。"""
    api_key = ""
    for env in _API_KEY_ENVS:
        value = os.environ.get(env, "").strip()
        if value:
            api_key = value
            break

    base = os.environ.get("CLARIFY_LLM_BASE_URL", _DEFAULT_BASE).rstrip("/")
    model = os.environ.get("CLARIFY_LLM_MODEL", _DEFAULT_MODEL)
    timeout = float(os.environ.get("CLARIFY_LLM_TIMEOUT", "60"))
    return {"api_key": api_key, "base_url": base, "model": model, "timeout": timeout}


_SYSTEM_ZH = """你是技术文档编辑，专门把口语化的需求改写成精确、可执行的书面表述。

规则：
1. 只做改写与补全，不改变用户已经明确说过的内容。
2. 不编造具体业务事实（人名、金额、日期、技术选型），缺什么就写进 questions。
3. refined 用中性、简洁的书面中文，去掉客套和语气词。
4. prompt 是给另一个 AI 执行用的任务说明，必须包含目标、约束、交付物、验收标准。
5. 严格输出 JSON，不要任何额外文字。

输出 JSON 结构：
{
  "refined": "改写后的段落",
  "prompt": "给执行方 AI 的完整提示词",
  "assumptions": ["补充的合理假设"],
  "open_questions": [
    {"question": "需要问用户的问题", "dimension": "维度", "suggestion": "可衡量的参考量纲"}
  ]
}"""

_SYSTEM_EN = """You are a technical editor who rewrites vague natural language into precise, executable specs.

Rules:
1. Only rewrite and complete. Never change what the user already stated explicitly.
2. Never invent business facts (names, amounts, dates, tech choices). Put gaps into questions.
3. "refined" must be neutral, concise written English.
4. "prompt" is for another AI to execute; include goal, constraints, deliverables, acceptance.
5. Output strict JSON only.

Schema:
{
  "refined": "string",
  "prompt": "string",
  "assumptions": ["string"],
  "open_questions": [
    {"question": "string", "dimension": "string", "suggestion": "string"}
  ]
}"""


def _build_messages(spec: Spec, lang: str) -> list[dict]:
    facts = {
        "original": spec.original,
        "cleaned": spec.cleaned,
        "domain": spec.domain,
        "action": spec.action,
        "object": spec.obj,
        "must": spec.must,
        "must_not": spec.must_not,
        "limits": spec.limits,
        "deadline": spec.times,
        "deliverables": spec.deliverables,
        "acceptance": spec.acceptance,
        "detected_issues": spec.open_questions,
    }
    system = _SYSTEM_ZH if lang == "zh" else _SYSTEM_EN
    user = (
        "以下是用规则引擎已抽取的事实，请据此改写。已抽取的字段视为用户明确表述，不要修改其含义：\n\n"
        + json.dumps(facts, ensure_ascii=False, indent=2)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _post(cfg: dict, messages: list[dict]) -> str:
    url = f"{cfg['base_url']}/chat/completions"
    body = json.dumps({
        "model": cfg["model"],
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 1600,
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {cfg['api_key']}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=cfg["timeout"]) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        raise RuntimeError(f"LLM 接口返回 {e.code}: {detail}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"无法连接 LLM 服务: {e.reason}") from e

    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError) as e:
        raise RuntimeError(f"LLM 响应格式异常: {str(data)[:200]}") from e


def _parse_json(text: str) -> dict:
    """模型经常裹一层 ```json，这里做容错提取。"""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise


def enhance(spec: Spec, lang: str = "zh") -> Spec:
    """调用 LLM 增强 spec，失败时由调用方决定是否退回原结果。"""
    cfg = load_config()
    if not cfg["api_key"]:
        raise RuntimeError(
            "未配置 API key。请设置 CLARIFY_LLM_API_KEY（或 OPENAI_API_KEY）等环境变量。"
        )

    raw = _post(cfg, _build_messages(spec, lang))
    parsed = _parse_json(raw)

    refined = parsed.get("refined")
    if isinstance(refined, str) and refined.strip():
        spec.refined = refined.strip()

    prompt = parsed.get("prompt")
    if isinstance(prompt, str) and prompt.strip():
        spec.prompt = prompt.strip()

    extra_assumptions = parsed.get("assumptions")
    if isinstance(extra_assumptions, list):
        for item in extra_assumptions:
            if isinstance(item, str) and item.strip() and item not in spec.assumptions:
                spec.assumptions.append(item.strip())

    extra_questions = parsed.get("open_questions")
    if isinstance(extra_questions, list):
        existing = {q.get("question") for q in spec.open_questions}
        for item in extra_questions:
            if not isinstance(item, dict):
                continue
            question = str(item.get("question", "")).strip()
            if not question or question in existing:
                continue
            spec.open_questions.append({
                "kind": "llm",
                "term": "",
                "dimension": str(item.get("dimension", "")).strip() or "待确认",
                "question": question,
                "suggestion": str(item.get("suggestion", "")).strip(),
                "priority": 50,
            })
            existing.add(question)

    meta = dict(spec.meta)
    meta["engine"] = f"rules+llm({cfg['model']})"
    meta["clarity_score"] = spec.clarity_score
    meta["issue_count"] = len(spec.open_questions)
    spec.meta = meta
    return spec
