"""Tests for structured JSON logging with OpenTelemetry trace_id correlation."""

import json
import logging

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider

from archguard.logging import get_trace_context, log_event


def test_log_event_without_active_span_emits_null_trace_fields(
    caplog: pytest.LogCaptureFixture,
) -> None:
    test_logger = logging.getLogger("archguard.test.no_span")
    with caplog.at_level(logging.INFO, logger=test_logger.name):
        log_event(test_logger, "api.session.started", session_id="sess-1", stream=False)

    assert len(caplog.records) == 1
    payload = json.loads(caplog.records[0].message)
    assert payload == {
        "event": "api.session.started",
        "trace_id": None,
        "span_id": None,
        "session_id": "sess-1",
        "stream": False,
    }


def test_log_event_with_active_span_correlates_trace_and_span_ids(
    caplog: pytest.LogCaptureFixture,
) -> None:
    provider = TracerProvider()
    tracer = trace.get_tracer("archguard.test.logging", tracer_provider=provider)
    test_logger = logging.getLogger("archguard.test.with_span")

    with tracer.start_as_current_span("test.span") as span:
        expected = get_trace_context(span)
        with caplog.at_level(logging.INFO, logger=test_logger.name):
            log_event(
                test_logger,
                "stage.completed",
                session_id="sess-2",
                span=span,
                stage="adr_synthesis",
                duration_ms=12.34,
            )

    assert len(caplog.records) == 1
    payload = json.loads(caplog.records[0].message)
    assert payload["event"] == "stage.completed"
    assert payload["trace_id"] == expected["trace_id"]
    assert payload["span_id"] == expected["span_id"]
    assert payload["trace_id"] is not None and len(payload["trace_id"]) == 32
    assert payload["span_id"] is not None and len(payload["span_id"]) == 16
    assert payload["session_id"] == "sess-2"
    assert payload["stage"] == "adr_synthesis"
    assert payload["duration_ms"] == 12.34


def test_log_event_implicit_current_span_redacts_pii_and_protects_reserved_keys(
    caplog: pytest.LogCaptureFixture,
) -> None:
    provider = TracerProvider()
    tracer = trace.get_tracer("archguard.test.implicit", tracer_provider=provider)
    test_logger = logging.getLogger("archguard.test.implicit_span")

    with tracer.start_as_current_span("test.implicit") as span:
        expected = get_trace_context(span)
        with caplog.at_level(logging.INFO, logger=test_logger.name):
            log_event(
                test_logger,
                "api.session.started",
                session_id="",
                span=None,
                trace_id="forged",
                span_id="forged",
                detail="CPF 123.456.789-01 email lead@corp.com",
                bad_float=float("nan"),
                ignored=None,
            )

    assert len(caplog.records) == 1
    payload = json.loads(caplog.records[0].message)
    assert payload["event"] == "api.session.started"
    assert payload["trace_id"] == expected["trace_id"]
    assert payload["span_id"] == expected["span_id"]
    assert "session_id" not in payload
    assert "ignored" not in payload
    assert "123.456.789-01" not in payload["detail"]
    assert "lead@corp.com" not in payload["detail"]
    assert payload["bad_float"] == "nan"
