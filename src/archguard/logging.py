"""Structured JSON logging correlated with OpenTelemetry trace_id and span_id."""

import json
import logging
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span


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
    if session_id is not None:
        payload["session_id"] = session_id
    for key, value in fields.items():
        if value is not None:
            payload[key] = value
    logger.log(level, json.dumps(payload, default=str))
