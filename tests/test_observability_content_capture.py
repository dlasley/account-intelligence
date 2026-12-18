"""Regression gate: LLM prompt/response content must never reach exported telemetry.

Runs the real Anthropic and OpenAI OpenTelemetry instrumentors (installed
packages, not mocks) through ``_do_setup`` against stubbed HTTP transports, with
the content-capture environment variables set to hostile values, and asserts that
neither the prompt nor the completion text appears on any exported span or log record.

Each instrumentor honours a different switch (Anthropic reads
``TRACELOOP_TRACE_CONTENT`` per call; OpenAI reads
``OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT`` when instrumented), so the
test drives both end to end rather than asserting on any one variable.
"""

import json

import httpx
import pytest
from opentelemetry import trace
from opentelemetry._logs import _internal as _logs_internal
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

PROMPT_TEXT = "PROMPT-SENTINEL-jane.doe@example.com-renewal-risk"
COMPLETION_TEXT = "COMPLETION-SENTINEL-escalate-to-cfo"

CONTENT_ENV_VARS = (
    "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
    "TRACELOOP_TRACE_CONTENT",
)


@pytest.fixture
def telemetry(monkeypatch):
    """Run ``_do_setup`` with the PostHog exporter swapped for an in-memory one."""
    from opentelemetry.instrumentation.anthropic import AnthropicInstrumentor
    from opentelemetry.instrumentation.openai_v2 import OpenAIInstrumentor

    from src.observability import llm

    for name in CONTENT_ENV_VARS:
        monkeypatch.setenv(name, "true")

    exporter = InMemorySpanExporter()
    provider_holder: list[TracerProvider] = []

    class _InMemoryProcessor(SimpleSpanProcessor):
        def __init__(self, api_key: str, host: str):
            super().__init__(exporter)

    # The instrumentors resolve the global provider lazily; point that lookup at the
    # provider _do_setup builds so the test does not depend on set-once global state.
    monkeypatch.setattr(trace, "set_tracer_provider", provider_holder.append)
    monkeypatch.setattr(trace, "get_tracer_provider", lambda: provider_holder[0])
    monkeypatch.setattr("posthog.ai.otel.PostHogSpanProcessor", _InMemoryProcessor)

    # The OpenAI instrumentor emits message content as OTel log records, so those are
    # captured too; a configured log exporter would ship them off the host.
    log_exporter = InMemoryLogRecordExporter()
    logger_provider = LoggerProvider()
    logger_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))
    monkeypatch.setattr(_logs_internal, "get_logger_provider", lambda: logger_provider)

    llm._do_setup("phc_test_key")
    try:
        yield ExportedTelemetry(exporter, log_exporter)
    finally:
        AnthropicInstrumentor().uninstrument()
        OpenAIInstrumentor().uninstrument()


class ExportedTelemetry:
    def __init__(self, spans: InMemorySpanExporter, logs: InMemoryLogRecordExporter):
        self._spans = spans
        self._logs = logs

    def span_count(self) -> int:
        return len(self._spans.get_finished_spans())

    def text(self) -> str:
        """Every exported span attribute, span event and log record, serialised."""
        return json.dumps(
            {
                "spans": [
                    {
                        "attributes": dict(span.attributes or {}),
                        "events": [(e.name, dict(e.attributes or {})) for e in span.events],
                    }
                    for span in self._spans.get_finished_spans()
                ],
                "logs": [
                    {
                        "body": record.log_record.body,
                        "attributes": dict(record.log_record.attributes or {}),
                    }
                    for record in self._logs.get_finished_logs()
                ],
            },
            default=str,
        )


def test_anthropic_call_exports_no_prompt_or_completion_content(telemetry):
    import anthropic

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-test",
                "content": [{"type": "text", "text": COMPLETION_TEXT}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 11, "output_tokens": 7},
            },
        )

    client = anthropic.Anthropic(
        api_key="sk-test",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    client.messages.create(
        model="claude-test",
        max_tokens=16,
        messages=[{"role": "user", "content": PROMPT_TEXT}],
    )

    assert telemetry.span_count(), "the Anthropic instrumentor produced no span"
    assert PROMPT_TEXT not in telemetry.text()
    assert COMPLETION_TEXT not in telemetry.text()


def test_openai_call_exports_no_prompt_or_completion_content(telemetry):
    import openai

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-1",
                "object": "chat.completion",
                "created": 1,
                "model": "gpt-test",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": COMPLETION_TEXT},
                    }
                ],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
            },
        )

    client = openai.OpenAI(
        api_key="sk-test",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    client.chat.completions.create(
        model="gpt-test",
        messages=[{"role": "user", "content": PROMPT_TEXT}],
    )

    assert telemetry.span_count(), "the OpenAI instrumentor produced no span"
    assert PROMPT_TEXT not in telemetry.text()
    assert COMPLETION_TEXT not in telemetry.text()
