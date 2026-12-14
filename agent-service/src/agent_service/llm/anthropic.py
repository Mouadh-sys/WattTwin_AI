"""Anthropic Messages API adapter (tool use). Pure converters + injectable HTTP for tests."""

from __future__ import annotations

from typing import Any

from .base import LLM, MALFORMED, LLMResponse, Message, ToolCall, ToolDef
from .http import PostFn, post_json


def to_payload(model: str, system: str, messages: list[Message], tools: list[ToolDef], max_tokens: int = 1500) -> dict[str, Any]:
    msgs: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "user":
            msgs.append({"role": "user", "content": m.content})
        elif m.role == "assistant":
            blocks: list[dict[str, Any]] = []
            if m.content:
                blocks.append({"type": "text", "text": m.content})
            blocks += [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.arguments if MALFORMED not in c.arguments else {}} for c in m.tool_calls]
            msgs.append({"role": "assistant", "content": blocks or [{"type": "text", "text": "..."}]})
        elif m.role == "tool":
            block = {"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content}
            if msgs and msgs[-1]["role"] == "user" and isinstance(msgs[-1]["content"], list):
                msgs[-1]["content"].append(block)
            else:
                msgs.append({"role": "user", "content": [block]})
    return {"model": model, "max_tokens": max_tokens, "temperature": 0, "system": system, "messages": msgs,
            "tools": [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]}


def from_response(resp: dict[str, Any]) -> LLMResponse:
    text, calls = [], []
    for b in resp.get("content", []):
        if b.get("type") == "text":
            text.append(b.get("text", ""))
        elif b.get("type") == "tool_use":
            inp = b.get("input")
            calls.append(ToolCall(b["id"], b["name"], inp if isinstance(inp, dict) else {MALFORMED: str(inp)[:200]}))
    u = resp.get("usage", {})
    return LLMResponse("".join(text), calls, int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0)))


class AnthropicLLM(LLM):
    name = "anthropic"

    def __init__(self, model: str, api_key: str, base_url: str = "https://api.anthropic.com", timeout: int = 60, post: PostFn = post_json) -> None:
        if not model or not api_key:
            raise ValueError("anthropic provider needs WATTTWIN_AGENT_LLM_MODEL and WATTTWIN_AGENT_LLM_API_KEY")
        self.model, self.key, self.url, self.timeout, self._post = model, api_key, base_url.rstrip("/") + "/v1/messages", timeout, post

    def complete(self, system: str, messages: list[Message], tools: list[ToolDef]) -> LLMResponse:
        body = to_payload(self.model, system, messages, tools)
        return from_response(self._post(self.url, {"x-api-key": self.key, "anthropic-version": "2023-06-01"}, body, self.timeout))
