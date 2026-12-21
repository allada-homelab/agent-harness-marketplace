---
type: Best-Practice Rule
title: Prefer `ENTRYPOINT` (exec form) + `CMD` over shell-form commands
description: Prefer `ENTRYPOINT` (exec form) + exec-form `CMD` over shell form; single quotes silently fall back to shell form, a derived `ENTRYPOINT` resets an inherited `CMD`, and on a shell-less distroless/`scratch` final stage shell form fails at start.
tags: [signals, configuration]
x-bp-when: dockerfile
generated: {by: "process:rules-sweep", at: "2026-12-21T14:53:58.545463Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:53:58.545463Z", x-bp-against: "distroless@6e0856fa6150; Docker Engine 29.9.0, Compose v5.6.0, cosign v3.1.7"}
---

**What.** Use the JSON array (exec) form: `ENTRYPOINT ["python", "-m", "app"]`.
Avoid the shell form: `ENTRYPOINT python -m app`.

**Why.** Shell form wraps your process in `/bin/sh -c "..."`, making the
shell PID 1 instead of your app. Signals (`SIGTERM`) go to the shell, not
your process, so graceful shutdown breaks. Exec form runs your binary
directly as PID 1.

**How.**

```dockerfile
# good — exec form, app is PID 1 (combine with DOCKER-006 for proper init)
ENTRYPOINT ["python", "-m", "src.main"]
CMD ["--port", "8080"]
```

```dockerfile
# bad — sh -c wraps the process; signals don't reach python
ENTRYPOINT python -m src.main
```

Three ways an exec form silently stops being one (see
[ENTRYPOINT](https://docs.docker.com/reference/dockerfile/#entrypoint)):

- **Single quotes.** Exec form "is parsed as a JSON array, which means that
  you must use double-quotes". `ENTRYPOINT ['echo','hi']` is not an
  error: it becomes shell form. `docker image inspect` shows
  `["/bin/sh","-c","['echo','hi']"]`.
- **Shell-form `CMD` under an exec-form `ENTRYPOINT`.** The `CMD` is
  wrapped in `/bin/sh -c` and handed to the entrypoint as arguments.
  `ENTRYPOINT ["echo"]` plus `CMD hello world` prints
  `/bin/sh -c hello world`. Write both in exec form.
- **`ENTRYPOINT` in a derived image.** "If `CMD` is defined from the base
  image, setting `ENTRYPOINT` will reset `CMD` to an empty value." Redeclare
  `CMD` after `ENTRYPOINT` when the image needs default arguments.

Where shell form is unavoidable, start the command with `exec`
(`ENTRYPOINT exec top -b`) so the process replaces the shell. This and the
entrypoint-script advice below apply only to bases that ship a shell.

When you need shell features (env var expansion, command chaining), use an
entrypoint script:

```dockerfile
COPY entrypoint.sh /usr/local/bin/entrypoint
ENTRYPOINT ["/usr/local/bin/entrypoint"]
CMD ["myapp"]
```

The script itself can use shell features, but the `ENTRYPOINT` directive
stays in exec form. **Critical footgun:** the script must end with
`exec "$@"` (or `exec <cmd>`), not a bare invocation. Without `exec`,
the script remains PID 1 and your real process becomes a child — signals
hit the script, not your app, and you've recreated exactly the problem
the exec form was meant to fix:

```bash
#!/usr/bin/env sh
set -e
# ... init work ...

# good — replaces shell with the command; signals reach the app
exec "$@"
```

```bash
#!/usr/bin/env sh
# bad — script stays PID 1, signals don't reach the app
"$@"
```

This is the single most common way exec-form entrypoints still get signal
handling wrong.

**Shell-less final stages (distroless, `scratch`).** Exec form is mandatory
there, not just preferred: with no `/bin/sh` a shell-form `ENTRYPOINT` or `CMD`
fails at container start, and so do the `exec`-prefixed shell form and an
entrypoint script that ends in `exec "$@"`. The distroless README:

Source: https://github.com/GoogleContainerTools/distroless/blob/6e0856fa61503fea861c0dbd87278c1ccca3a51e/README.md#L65-L82

> Note that distroless images by default do not contain a shell.
> That means the Dockerfile `ENTRYPOINT` command, when defined, must be specified in `vector` form, to avoid the container runtime prefixing with a shell.
> …
> For the same reasons, if the entrypoint is set to the empty vector, the CMD command should be specified in `vector` form (see examples below).
> Note that by default static, base and cc images have the empty vector entrypoint.

So on `static`, `base` and `cc` write `CMD ["/app"]`, never `CMD /app`. Observed
on Docker Engine 29.9.0 (Compose 5.6.0): a `CMD echo hi` on
`gcr.io/distroless/static-debian13:nonroot` fails with
`exec: "/bin/sh": stat /bin/sh: no such file or directory` (exit 127), and an
exec-form `ENTRYPOINT ["/bin/sh", "-c", "exec true"]` fails the same way. The
`:debug` tags add a busybox shell but are for debugging only (SEC-032). A
separate `scratch` build was not run; it has no shell by construction.

**When NOT to apply.** Almost never. The exec form is strictly better
unless you specifically need shell-feature expansion at startup, in which
case use an entrypoint script, on a base that ships a shell.
