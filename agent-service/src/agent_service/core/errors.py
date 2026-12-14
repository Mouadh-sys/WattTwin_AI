"""Service errors. Codes are a closed vocabulary so they are safe to show to an LLM."""

from __future__ import annotations


class AgentServiceError(Exception):
    code = "INTERNAL_ERROR"

    def __init__(self, message: str = "", code: str | None = None) -> None:
        super().__init__(message or (code or self.code))
        if code:
            self.code = code


class SchemaError(AgentServiceError):
    code = "SCHEMA_INVALID"

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


class PolicyError(AgentServiceError):
    """A governance rule refused the action (gate closed, budget, unknown tool...)."""

    code = "POLICY_DENIED"


class NotFoundError(AgentServiceError):
    code = "NOT_FOUND"


class AuthError(AgentServiceError):
    code = "UNAUTHENTICATED"


class ForbiddenError(AgentServiceError):
    code = "FORBIDDEN"


class ConflictError(AgentServiceError):
    code = "CONFLICT"
