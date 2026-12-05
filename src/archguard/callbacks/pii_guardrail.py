"""Deterministic PII and secret redaction guardrail (INV-1, OKR-3)."""

import re
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse

_BEARER_TOKEN_PATTERN = re.compile(
    r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}",
    re.IGNORECASE,
)

_API_KEY_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*['\"]?[A-Za-z0-9_.-]{8,}['\"]?"
    ),
)

_CPF_FORMATTED_PATTERN = re.compile(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
_CPF_DIGITS_PATTERN = re.compile(r"(?<!\d)\d{11}(?!\d)")
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def redact_text(text: str) -> str:
    """Mask CPFs, API keys, Bearer tokens, and email addresses in text."""
    redacted = _BEARER_TOKEN_PATTERN.sub("[REDACTED_BEARER_TOKEN]", text)
    for pattern in _API_KEY_PATTERNS:
        redacted = pattern.sub("[REDACTED_API_KEY]", redacted)
    redacted = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", redacted)
    redacted = _CPF_FORMATTED_PATTERN.sub("[REDACTED_CPF]", redacted)
    redacted = _CPF_DIGITS_PATTERN.sub("[REDACTED_CPF]", redacted)
    return redacted


def _redact_content_parts(content: Any) -> None:
    parts = getattr(content, "parts", None)
    if not parts:
        return
    for part in parts:
        text = getattr(part, "text", None)
        if isinstance(text, str) and text:
            part.text = redact_text(text)


def _redact_instruction(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value) if value else value
    if isinstance(value, list):
        return [_redact_instruction(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_instruction(item) for item in value)
    if getattr(value, "parts", None) is not None:
        _redact_content_parts(value)
    text = getattr(value, "text", None)
    if isinstance(text, str) and text:
        value.text = redact_text(text)
    return value


def redact_pii_before_model(
    callback_context: CallbackContext,
    llm_request: LlmRequest,
) -> LlmResponse | None:
    """Redact PII and secrets from LlmRequest before any model invocation."""
    del callback_context  # Pure, deterministic transformation on LlmRequest.

    for content in llm_request.contents or []:
        _redact_content_parts(content)

    config = getattr(llm_request, "config", None)
    sys_inst = getattr(config, "system_instruction", None)
    if sys_inst is not None:
        config.system_instruction = _redact_instruction(sys_inst)

    return None
