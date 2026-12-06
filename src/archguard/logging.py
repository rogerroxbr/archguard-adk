"""Structured JSON logging correlated with OpenTelemetry trace_id and span_id."""

import json
import logging
import math
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span

from archguard.callbacks.pii_guardrail import redact_text

_RESERVED_FIELDS = frozenset({"event", "trace_id", "span_id", "session_id"})


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _sanitize_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sanitize_value(item) for item in value]
    return value


def get_trace_context(span: Span | None = None) -> dict[str, str | None]:
    """Return active OpenTelemetry trace_id and span_id as hex strings when valid."""
    target_span = span if span is not None else trace.get_current_span()
    span_context = target_span.get_span_context() if target_span is not None else None
    if span_context is not None and span_context.is_valid:
        return {
            "trace_id": format(span_context.trace_id, "032x"),
            "span_id": format(span_context.span_id, "016x"),
        }
    return {"trace_id": None, "span_id": None}


def log_event(
    logger: logging.Logger,
    event: str,
    *,
    level: int = logging.INFO,
    session_id: str | None = None,
    span: Span | None = None,
    **fields: Any,
) -> None:
    """Emit a PII-free structured JSON log line with active OTel trace correlation."""
    payload: dict[str, Any] = {
        "event": event,
        **get_trace_context(span=span),
    }
    if session_id:
        payload["session_id"] = redact_text(session_id)
    for key, value in fields.items():
        if key not in _RESERVED_FIELDS and value is not None:
            payload[key] = _sanitize_value(value)
    logger.log(level, json.dumps(payload, default=str, allow_nan=False))
