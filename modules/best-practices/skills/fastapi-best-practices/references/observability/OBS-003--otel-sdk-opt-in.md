---
type: Best-Practice Rule
title: OTel API always instrumented; SDK/exporters only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set
description: Always instrument against the OTel API (FastAPI 0.142+ does it natively); start the SDK/exporters only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set.
tags: [observability, configuration]
x-bp-when: otel
---

**What.** On FastAPI 0.142+, use the native telemetry: install
`fastapi[standard]` (or `fastapi[opentelemetry]`) and set
`FASTAPI_OTEL_AUTO_CONFIGURE=true`. FastAPI records HTTP spans, metrics
and error logs against the API, and only when an OTLP endpoint is set does
it create SDK providers with OTLP exporters, which it flushes at lifespan
shutdown. On older FastAPI, a `from_environment()` factory returns the API's
`NoOpTracerProvider` / `NoOpMeterProvider` when
`OTEL_EXPORTER_OTLP_ENDPOINT` is unset or empty. When it's set, it builds
SDK providers: a `TracerProvider` with a
`BatchSpanProcessor(OTLPSpanExporter())`, a `MeterProvider` with a
`PeriodicExportingMetricReader(OTLPMetricExporter())`, and a `Resource`
that defaults `service.name` only when `OTEL_SERVICE_NAME` isn't set.
Either way the FastAPI and SQLAlchemy instrumentors run with those
providers, so the code path is the same with and without export. The
lifespan shuts the SDK providers down, which flushes buffered spans and
metrics.

**Why.** Instrumentation written against the API costs next to nothing
with no-op providers, so there's no second code path to keep in sync.
Gating the SDK on the endpoint means a developer's `pytest` or
`docker compose up` never tries to reach a collector that isn't there.
The exporters read the endpoint and service name from OTel's standard
variables, so a deployment configures them without app-specific
settings.
Sources: https://github.com/open-telemetry/opentelemetry-python/blob/v1.44.0/docs/api/index.rst,
https://github.com/open-telemetry/opentelemetry-specification/blob/v1.61.0/specification/protocol/exporter.md,
https://github.com/open-telemetry/opentelemetry-specification/blob/v1.61.0/specification/configuration/sdk-environment-variables.md,
https://fastapi.tiangolo.com/advanced/opentelemetry/

> By default, FastAPI uses configured providers without adding exporters. When automatic setup is enabled and an OTLP endpoint is set in the environment, FastAPI adds an exporter for that destination to each enabled provider.

> The OpenTelemetry Python API provides the core interfaces and no-op implementations for instrumenting applications with traces, metrics, and logs.

> - Default:  `http://localhost:4318` [1]
> - Env vars: `OTEL_EXPORTER_OTLP_ENDPOINT` `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` `OTEL_EXPORTER_OTLP_METRICS_ENDPOINT` `OTEL_EXPORTER_OTLP_LOGS_ENDPOINT`

> If `service.name` is also provided in `OTEL_RESOURCE_ATTRIBUTES`, then `OTEL_SERVICE_NAME` takes precedence.

**How.** On FastAPI 0.142+:

```python
from fastapi import FastAPI

# Probes would drown the real traffic.
app = FastAPI(telemetry={"exclude": lambda scope: scope["path"] in {"/healthz", "/readyz"}})
```

Deploy with `FASTAPI_OTEL_AUTO_CONFIGURE=true`, `OTEL_SERVICE_NAME=myapp`
and, for example, `OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318`.
Instrument the SQLAlchemy engine against the global providers FastAPI
sets (`SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine)`)
so an HTTP span and its SQL spans share a trace id.

On older FastAPI, wire the providers by hand:

```python
import os
from dataclasses import dataclass

from fastapi import FastAPI
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor


@dataclass(frozen=True)
class Telemetry:
    tracer_provider: trace.TracerProvider
    meter_provider: metrics.MeterProvider

    def shutdown(self) -> None:
        # SDK providers flush buffered spans/metrics; the no-op API providers have nothing to do.
        for provider in (self.tracer_provider, self.meter_provider):
            if isinstance(provider, TracerProvider | MeterProvider):
                provider.shutdown()


def from_environment() -> Telemetry:
    if not os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return Telemetry(trace.NoOpTracerProvider(), metrics.NoOpMeterProvider())
    # Attributes passed to Resource.create override the environment's, so only
    # default the service name when OTEL_SERVICE_NAME isn't set.
    defaults = {} if os.environ.get("OTEL_SERVICE_NAME") else {"service.name": "myapp"}
    resource = Resource.create(defaults)
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    meter_provider = MeterProvider(
        resource=resource,
        metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())],
    )
    return Telemetry(tracer_provider, meter_provider)


def instrument_app(app: FastAPI, telemetry: Telemetry) -> None:
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=telemetry.tracer_provider,
        meter_provider=telemetry.meter_provider,
        excluded_urls="healthz,readyz",  # probes would drown the real traffic
    )
```

Call `telemetry.shutdown()` in the lifespan's `finally` (FAPI-004), pair
with an explicit graceful-shutdown timeout (FAPI-100) and Compose
`stop_grace_period`
([COMPOSE-042](../../../containers-best-practices/references/compose/COMPOSE-042--stop-grace-period.md))
so buffered spans/metrics finish flushing before `SIGKILL`, and
instrument the SQLAlchemy engine with the same providers
(`SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine,
tracer_provider=..., meter_provider=...)`) so an HTTP span and its SQL
spans share a trace id. Deploy with, for example,
`OTEL_EXPORTER_OTLP_ENDPOINT=http://collector:4318`.

**When NOT to apply.** The spec gives `OTEL_EXPORTER_OTLP_ENDPOINT` a
default (`http://localhost:4318`), so "unset means off" is FastAPI's and
this factory's choice, not the spec's: a deployment that relies on a node-local
collector at that default must set the variable explicitly. FastAPI's
auto-configuration supports only the `otlp`/`none` exporters over
`http/protobuf`; anything else fails its setup with a logged warning and
the app runs without export, so configure those providers yourself and
pass `telemetry={"auto_configure": False}`. The native error logs carry
each unhandled exception's type, message and stack trace (FastAPI also
emits a `fastapi.validation.failed` warning per rejected request, without
the invalid input); messages can hold secrets or PII, so redact them in the
provider's log processors or set `telemetry={"logs": False}` when the
exporter leaves your trust boundary. Pick one HTTP layer: when
`FastAPIInstrumentor`'s middleware is present, the native HTTP telemetry
steps aside. In the fallback the
providers are wired by hand rather than by `opentelemetry-instrument`
auto-configuration, so `OTEL_TRACES_EXPORTER` isn't honoured and of
`OTEL_METRICS_EXPORTER` only `none` is (OBS-005); `OTEL_SDK_DISABLED`
still works, because the SDK providers check it themselves. A library
should depend on the API alone and never start an SDK.
