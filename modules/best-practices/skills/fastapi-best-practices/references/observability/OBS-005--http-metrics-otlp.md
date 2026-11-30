---
type: Best-Practice Rule
title: HTTP metrics as OTel metrics pushed over OTLP, on the stable `http.server.request.duration` (native on FastAPI 0.142+, else `OTEL_SEMCONV_STABILITY_OPT_IN=http`); `OTEL_METRICS_EXPORTER=none` turns them off
description: Push HTTP metrics over OTLP on the stable `http.server.request.duration` (native on FastAPI 0.142+, else `OTEL_SEMCONV_STABILITY_OPT_IN=http`); `OTEL_METRICS_EXPORTER=none` turns them off.
tags: [observability, configuration]
x-bp-when: otel
---

**What.** No `/metrics` scrape endpoint. On FastAPI 0.142+, the native
telemetry (OBS-003) records `http.server.request.duration` and
`http.server.active_requests` itself, exports them over OTLP when an
endpoint is set, and skips metric export when `OTEL_METRICS_EXPORTER=none`;
no opt-in variable or factory code is needed. On older FastAPI, with an
endpoint configured (OBS-003), a `MeterProvider` with a
`PeriodicExportingMetricReader(OTLPMetricExporter())` receives the
FastAPI and SQLAlchemy instrumentors' metrics. The image sets
`OTEL_SEMCONV_STABILITY_OPT_IN=http`, so the FastAPI instrumentation
records the stable `http.server.request.duration` histogram rather than
its older default names (set the same in the test configuration).
`OTEL_METRICS_EXPORTER=none` swaps in the no-op meter provider, for
example for a traces-only backend such as Jaeger, which takes OTLP
traces but answers OTLP metrics with 404.

**Why.** One OTLP endpoint carries traces and metrics to a collector, so
the app needs no extra port or scrape config, and the metric names
follow the stable semantic conventions that dashboards and backends
already know. Without the opt-in the instrumentation keeps emitting the
pre-stable names.
Sources: https://github.com/open-telemetry/semantic-conventions/blob/v1.44.0/docs/http/http-metrics.md,
https://github.com/open-telemetry/semantic-conventions/blob/v1.44.0/docs/non-normative/http-migration.md,
https://github.com/open-telemetry/opentelemetry-specification/blob/v1.61.0/specification/configuration/sdk-environment-variables.md

> `http.server.request.duration` | Histogram | `s` | Duration of HTTP server requests. | ![Stable](https://img.shields.io/badge/-stable-lightgreen)

> - `http` - emit the stable HTTP and networking conventions, and stop emitting the old HTTP and networking conventions that the instrumentation emitted previously.

> - The default behavior (in the absence of one of these values) is to continue emitting whatever version of the old HTTP and networking conventions the instrumentation was emitting previously.

> - `"none"`: No automatically configured exporter for metrics.

**How.** On FastAPI 0.142+, nothing beyond OBS-003's deployment
variables. On older FastAPI, in the OBS-003 factory:

```python
meter_provider: metrics.MeterProvider = metrics.NoOpMeterProvider()
if os.environ.get("OTEL_METRICS_EXPORTER", "otlp") != "none":
    meter_provider = MeterProvider(
        resource=resource,
        metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())],
    )
```

And in the image:

```dockerfile
# Emit the stable HTTP semantic conventions (http.server.request.duration).
ENV OTEL_SEMCONV_STABILITY_OPT_IN=http
```

**When NOT to apply.** A Prometheus-only stack with no collector is
simpler with a pull `/metrics` endpoint (the spec's `prometheus`
exporter). The opt-in variable only steers the contrib instrumentation:
drop it once the app uses FastAPI's native telemetry, or once the
instrumentation's next major version emits only the stable conventions.
