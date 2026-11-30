---
type: Best-Practice Rule
title: Use `BackgroundTasks` only for fire-and-forget work; escalate durable jobs to a queue
description: Use `BackgroundTasks` only for fire-and-forget work (never pass the request DB session into a background task); escalate durable jobs to a queue.
tags: [concurrency, error-handling]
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

**How.**

```python
@router.post("/signup")
async def signup(data: SignupIn, bg: BackgroundTasks, request: Request) -> UserOut:
    user = await create_user(data)
    # Pass plain values (IDs, email), NEVER the request's AsyncSession — the
    # request session is closed by the time the background task runs (FAPI-031/095).
    bg.add_task(send_welcome_email, user.email)   # fire-and-forget, OK to lose
    # If a background task needs the DB, pass session_factory and open a fresh session inside it:
    bg.add_task(record_signup_audit, request.app.state.session_factory, user.id)
    return user
```

**When NOT to apply.** The rule is the boundary itself — anything
retryable, long-running, or that must survive a restart crosses it and
belongs in a task queue, not `BackgroundTasks`.
