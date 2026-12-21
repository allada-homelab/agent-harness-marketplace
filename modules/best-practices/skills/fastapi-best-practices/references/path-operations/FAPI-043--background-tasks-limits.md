---
type: Best-Practice Rule
title: Use `BackgroundTasks` only for fire-and-forget work; escalate durable jobs to a queue
description: Use `BackgroundTasks` only for fire-and-forget work (never pass the request DB session into a background task); escalate durable jobs to a queue.
tags: [concurrency, error-handling]
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:55.844105Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:55.844105Z", x-bp-against: "FastAPI 0.168.3 (be154114d8e4), TestClient run of default-scope and scope=function yield dependency with BackgroundTasks"}
sources:
  - {id: "fastapi-advanced-dependencies", resource: "https://github.com/fastapi/fastapi/blob/be154114d8e4/docs/en/docs/advanced/advanced-dependencies.md"}
  - {id: "fastapi-release-notes", resource: "https://github.com/fastapi/fastapi/blob/be154114d8e4/docs/en/docs/release-notes.md"}
---

**What.** `BackgroundTasks.add_task(...)` fits short, non-critical,
post-response work: sending one notification email, writing an audit
entry, bumping a counter. It is not for anything needing retries,
persistence, progress, or more than a second or two of work.

**Why.** Background tasks run in the same process as the web server —
there is no retry, no persistence, and the task dies with the worker. An
email that fails because SMTP blipped is simply lost; a "background"
report that takes 30s ties up the worker and still vanishes on a deploy
restart. Durable work needs a real queue (ARQ for async-native, Celery/RQ
otherwise) with its own broker and retry semantics.

Pass IDs, not the request's DB session. Whether that session is still
usable inside the task depends on the dependency's scope: with the default
`Depends(scope="request")` the exit code after `yield` runs after the
response is sent, so the task sees an open session (checked on FastAPI
0.168.3) and the session's cleanup waits until the task finishes. With
`scope="function"` the exit code runs right after the path operation
returns, so the task sees a closed one. Either way the session belongs to
the request, not to the task: the request's transaction and connection stay open until
the task finishes.
FastAPI's docs say a background task should "create the resources for
background tasks inside the background task itself" and use only data that
does not depend on the resources of dependencies with `yield`, so pass the
ID and re-read the object with a new session.

**How.**

```python
@router.post("/signup")
async def signup(data: SignupIn, bg: BackgroundTasks, request: Request) -> UserOut:
    user = await create_user(data)
    # Pass plain values (IDs, email), NEVER the request's AsyncSession: the task
    # would borrow a session owned by the request's dependency (FAPI-031/095).
    bg.add_task(send_welcome_email, user.email)   # fire-and-forget, OK to lose
    # If a background task needs the DB, pass session_factory and open a fresh session inside it:
    bg.add_task(record_signup_audit, request.app.state.session_factory, user.id)
    return user
```

**When NOT to apply.** The rule is the boundary itself — anything
retryable, long-running, or that must survive a restart crosses it and
belongs in a task queue, not `BackgroundTasks`.
