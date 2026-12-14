from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

MALFORMED = "__malformed__"


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]  # {MALFORMED: raw} when the model produced invalid JSON


@dataclass
class Message:
    role: str  # user | assistant | tool
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    tool_name: str | None = None
    data: dict[str, Any] | None = None  # raw envelope for tool messages (used by mock LLMs only)


@dataclass
class ToolDef:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class LLM(ABC):
    name = "llm"

    @abstractmethod
    def complete(self, system: str, messages: list[Message], tools: list[ToolDef]) -> LLMResponse: ...
