"""Traces in the standard format. Set OTEL_EXPORTER_OTLP_ENDPOINT to send them to Langfuse or any other viewer."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from typing import Any

from opentelemetry import trace


@lru_cache(maxsize=1)
def _set_up() -> None:
    """Without an address this does nothing, and spans cost nothing."""
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": "niyukti"}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)


@contextmanager
def span(name: str, about: dict[str, Any]) -> Iterator[trace.Span]:
    _set_up()
    with trace.get_tracer("niyukti").start_as_current_span(name, attributes=about) as s:
        yield s
