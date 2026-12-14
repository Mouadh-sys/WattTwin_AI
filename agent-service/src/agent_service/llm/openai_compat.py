"""OpenAI-compatible chat-completions adapter.

Works with compatible hosted providers (such as Groq) and local runtimes
(such as Ollama, vLLM and LM Studio).
"""

from __future__ import annotations

import json
from typing import Any

from .base import LLM, MALFORMED, LLMResponse, Message, ToolCall, ToolDef
from .http import PostFn, post_json


def to_payload(model: str, system: str, messages: list[Message], tools: list[ToolDef]) -> dict[str, Any]:
    msgs: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for m in messages:
        if m.role == "user":
            msgs.append({"role": "user", "content": m.content})
        elif m.role == "assistant":
            d: dict[str, Any] = {"role": "assistant", "content": m.content or None}
            if m.tool_calls:
                d["tool_calls"] = [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": json.dumps({} if MALFORMED in c.arguments else c.arguments)}} for c in m.tool_calls]
            msgs.append(d)
        elif m.role == "tool":
            msgs.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content})
    return {"model": model, "temperature": 0, "seed": 7, "messages": msgs,
            "tools": [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}} for t in tools]}


def from_response(resp: dict[str, Any]) -> LLMResponse:
    msg = (resp.get("choices") or [{}])[0].get("message", {})
    calls = []
    for i, c in enumerate(msg.get("tool_calls") or []):
        fn = c.get("function", {})
        try:
            args = json.loads(fn.get("arguments") or "{}")
            if not isinstance(args, dict):
                raise ValueError
        except ValueError:
            args = {MALFORMED: str(fn.get("arguments"))[:200]}
        calls.append(ToolCall(c.get("id") or f"tc_{i}", fn.get("name", ""), args))
    u = resp.get("usage", {})
    return LLMResponse(msg.get("content") or "", calls, int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0)))


class OpenAICompatLLM(LLM):
    name = "openai_compat"

    def __init__(self, model: str, base_url: str, api_key: str = "", timeout: int = 60, post: PostFn = post_json) -> None:
        if not model or not base_url:
            raise ValueError("openai_compat provider needs WATTTWIN_AGENT_LLM_MODEL and WATTTWIN_AGENT_LLM_BASE_URL")
        self.model, self.url, self.key, self.timeout, self._post = model, base_url.rstrip("/") + "/chat/completions", api_key, timeout, post

    def complete(self, system: str, messages: list[Message], tools: list[ToolDef]) -> LLMResponse:
        h = {"authorization": f"Bearer {self.key}"} if self.key else {}
        return from_response(self._post(self.url, h, to_payload(self.model, system, messages, tools), self.timeout))
