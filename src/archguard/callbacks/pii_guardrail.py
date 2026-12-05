"""Deterministic PII and secret redaction guardrail (INV-1, OKR-3)."""

import re
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models import LlmRequest, LlmResponse

_BEARER_TOKEN_PATTERN = re.compile(
    r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}",
    re.IGNORECASE,
)

_BASIC_AUTH_PATTERN = re.compile(
    r"\bBasic\s+[A-Za-z0-9+/=]{8,}",
    re.IGNORECASE,
)

_PEM_PRIVATE_KEY_PATTERN = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)

_CREDENTIALED_URL_PATTERN = re.compile(
    r"(\b[a-zA-Z][a-zA-Z0-9+.-]*://)([^:\s/@]+):([^@\s]+)@"
)

_API_KEY_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|secret[_-]?key|access[_-]?token|password|passwd|pwd)"
        r"\s*[:=]\s*(?:'[^'\n]{4,}'|\"[^\"\n]{4,}\"|[^\s,;'\")\]}]{8,})"
    ),
)

_CPF_FORMATTED_PATTERN = re.compile(r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)")
_CPF_DIGITS_PATTERN = re.compile(r"(?<!\d)\d{11}(?!\d)")
_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def redact_text(text: str) -> str:
    """Mask CPFs, API keys, Bearer/Basic tokens, PEM keys, URL credentials, and emails."""
    redacted = _PEM_PRIVATE_KEY_PATTERN.sub("[REDACTED_PRIVATE_KEY]", text)
    redacted = _BEARER_TOKEN_PATTERN.sub("[REDACTED_BEARER_TOKEN]", redacted)
    redacted = _BASIC_AUTH_PATTERN.sub("[REDACTED_BASIC_AUTH]", redacted)
    redacted = _CREDENTIALED_URL_PATTERN.sub(r"\1[REDACTED_CREDENTIALS]@", redacted)
    for pattern in _API_KEY_PATTERNS:
        redacted = pattern.sub("[REDACTED_API_KEY]", redacted)
    redacted = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", redacted)
    redacted = _CPF_FORMATTED_PATTERN.sub("[REDACTED_CPF]", redacted)
    redacted = _CPF_DIGITS_PATTERN.sub("[REDACTED_CPF]", redacted)
    return redacted


def _redact_nested(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value) if value else value
    if isinstance(value, dict):
        return {k: _redact_nested(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_nested(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_nested(item) for item in value)
    return value


def _redact_part(part: Any) -> None:
    text = getattr(part, "text", None)
    if isinstance(text, str) and text:
        part.text = redact_text(text)

    function_call = getattr(part, "function_call", None)
    if function_call is not None and getattr(function_call, "args", None) is not None:
        function_call.args = _redact_nested(function_call.args)

    function_response = getattr(part, "function_response", None)
    if function_response is not None and getattr(function_response, "response", None) is not None:
        function_response.response = _redact_nested(function_response.response)

    executable_code = getattr(part, "executable_code", None)
    if executable_code is not None and isinstance(getattr(executable_code, "code", None), str):
        executable_code.code = redact_text(executable_code.code)

    code_result = getattr(part, "code_execution_result", None)
    if code_result is not None and isinstance(getattr(code_result, "output", None), str):
        code_result.output = redact_text(code_result.output)


def _redact_content_parts(content: Any) -> None:
    parts = getattr(content, "parts", None)
    if not parts:
        return
    for part in parts:
        _redact_part(part)


def _redact_instruction(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value) if value else value
    if isinstance(value, list):
        return [_redact_instruction(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_instruction(item) for item in value)
    if getattr(value, "parts", None) is not None:
        _redact_content_parts(value)
    else:
        _redact_part(value)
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
