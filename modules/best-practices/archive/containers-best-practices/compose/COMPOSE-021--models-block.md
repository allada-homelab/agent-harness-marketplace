---
type: Best-Practice Rule
title: Use the top-level `models:` block for AI model dependencies
description: Use the top-level `models:` block (Compose ≥2.38) for declarative AI-model dependencies via Docker Model Runner (Docker Engine or Desktop); `<KEY>_URL` / `<KEY>_MODEL` injected as env vars.
tags: [configuration, compatibility]
x-bp-when: compose
x-bp-requires: compose>=2.38
generated: {by: "process:defect-fix", at: "2026-12-21T04:34:04.824230Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:34:04.824230Z", x-bp-against: "compose-spec main schema; docker/compose v2.38.0 release notes"}
sources:
  - {id: "compose-spec-schema", resource: "https://github.com/compose-spec/compose-spec/blob/main/schema/compose-spec.json"}
  - {id: "compose-v2-38-0", resource: "https://github.com/docker/compose/releases/tag/v2.38.0"}
  - {id: "compose-models-ref", resource: "https://docs.docker.com/reference/compose-file/models/"}
---

**What.** Compose ≥2.38 ships a [Docker Model
Runner](https://docs.docker.com/ai/model-runner/)
integration (Model Runner runs on Docker Engine on Linux as well as
Docker Desktop): a top-level `models:` block declares language-model
dependencies the way `secrets:` and `configs:` declare other resources.
Services reference models, and Compose injects connection URLs as env
vars at start time.

```yaml
services:
  api:
    build: .
    models:
      - llm_small
      - llm_large
    # LLM_SMALL_URL / LLM_SMALL_MODEL and LLM_LARGE_URL / LLM_LARGE_MODEL are set in the container's env

models:
  llm_small:
    model: ai/llama3.2:1b
  llm_large:
    model: ai/llama3.3:70b
```

Cite: [compose-file/models](https://docs.docker.com/reference/compose-file/models/),
[Use AI models in Compose](https://docs.docker.com/ai/compose/models-and-compose/),
[Docker Model Runner](https://docs.docker.com/ai/model-runner/).

**Why.** Before `models:`, hooking a Compose app up to a local LLM
meant running an inference server (ollama, llama.cpp, vLLM) as a
separate service, exposing its port, and hand-wiring a connection URL
into the app. Three things go wrong:

1. **Boilerplate per app.** Every project re-implements the same "spin up ollama, point at it" pattern.
2. **Model lifecycle is wrong.** Models are large (gigabytes) and slow to download. Putting them inside an image bloats it; mounting them via volume requires out-of-band setup; pulling at startup adds minutes to `compose up`. None of those handle "share one model across many projects" well.
3. **No connection-URL convention.** Each project invents its own env var name. `OLLAMA_HOST`, `LLM_URL`, `OPENAI_API_BASE`, etc. — confusing across projects.

The `models:` block makes the model a first-class dependency: Compose
owns model lifecycle (downloads on demand, caches across projects), and
the connection details are injected via a predictable env var name
pattern derived from the model key — `<KEY>_URL` and `<KEY>_MODEL`
(`llm_small` → `LLM_SMALL_URL`, `LLM_SMALL_MODEL`), no prefix.

The Model Runner backend is OpenAI-compatible, so the app side can use
any OpenAI client by pointing it at the injected URL:

```python
from openai import OpenAI
client = OpenAI(base_url=os.environ["LLM_SMALL_URL"], api_key="not-needed")
```

**How.** Minimal "summarizer with two models" example:

```yaml
services:
  summarizer:
    build: .
    models:
      - small        # SMALL_URL, SMALL_MODEL
      - large        # LARGE_URL, LARGE_MODEL
    ports: ["8000:8000"]

models:
  small:
    model: ai/llama3.2:1b
    context_size: 4096
  large:
    model: ai/llama3.3:70b
    context_size: 8192
```

To rename the injected env var (e.g. for legacy apps that expect a
specific name):

```yaml
services:
  summarizer:
    models:
      llm:
        endpoint_var: OPENAI_API_BASE     # → OPENAI_API_BASE=http://...
        model_var:    OPENAI_MODEL_NAME   # → OPENAI_MODEL_NAME=ai/llama3.2:1b

models:
  llm:
    model: ai/llama3.2:1b
```

A model entry has no `external:` form: the compose-spec schema requires
`model` and allows only `model`, `name`, `context_size` and `runtime_flags`.
A model you already pulled with `docker model pull` is named the same way,
by its OCI reference in `model:`:

```yaml
models:
  llm:
    model: ai/llama3.2:1b
```

The `ai/` namespace on Docker Hub hosts the community-curated model
collection; you can also reference any OCI artifact in the
[OCI Artifact Manifest format](https://github.com/opencontainers/image-spec/blob/main/manifest.md)
that the Model Runner understands.

**When NOT to apply.**

- Production deployments — Model Runner is a single-host feature. Production model serving belongs on a real inference platform (vLLM, TGI, managed model API). Use `models:` for local dev / dev containers; use a proper inference service in production.
- Compose <2.38, or hosts without Model Runner installed (on Linux it is a separate Docker Engine plugin). Model dependencies don't resolve without it.
- Models large enough that disk pressure becomes a real constraint — multiple devs each pulling 40GB of weights can saturate a build farm fast. For shared-runner CI, prefer pointing at a hosted model API.
