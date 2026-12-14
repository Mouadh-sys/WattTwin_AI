from __future__ import annotations

from ..core.config import Settings
from .base import LLM, LLMResponse, Message, ToolCall, ToolDef
from .mock import ATTACKS, AdversarialLLM, HonestScriptedLLM


def build_llm(spec: str, settings: Settings) -> LLM:
    """spec: 'mock' | 'mock_adversarial:<attack>' | 'configured' (provider from settings)."""
    if spec.startswith("mock"):
        if not settings.allow_mock_llm:
            raise PermissionError("mock LLMs are disabled in production")
        if spec == "mock":
            return HonestScriptedLLM()
        _, _, attack = spec.partition(":")
        return AdversarialLLM(attack)
    if spec != "configured":
        raise ValueError("llm must be 'mock', 'mock_adversarial:<attack>' or 'configured'")
    if settings.llm_provider == "anthropic":
        from .anthropic import AnthropicLLM
        return AnthropicLLM(settings.llm_model, settings.llm_api_key, settings.llm_base_url or "https://api.anthropic.com", settings.llm_timeout_s)
    if settings.llm_provider == "openai_compat":
        from .openai_compat import OpenAICompatLLM
        return OpenAICompatLLM(settings.llm_model, settings.llm_base_url, settings.llm_api_key, settings.llm_timeout_s)
    if settings.llm_provider == "mock" and settings.allow_mock_llm:
        return HonestScriptedLLM()
    raise ValueError(f"unsupported llm provider {settings.llm_provider!r}")


__all__ = ["ATTACKS", "LLM", "AdversarialLLM", "HonestScriptedLLM", "LLMResponse", "Message", "ToolCall", "ToolDef", "build_llm"]
