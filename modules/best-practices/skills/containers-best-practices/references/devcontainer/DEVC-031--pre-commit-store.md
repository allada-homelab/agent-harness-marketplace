---
type: Best-Practice Rule
title: Share one pre-commit store at a constant path; never run `pre-commit gc` or `clean` on it
description: Share one pre-commit store at a constant path (`PRE_COMMIT_HOME`); never run `pre-commit gc` (deletes other containers' repos) or `pre-commit clean` on it.
tags: [caching, volumes]
x-bp-when: devcontainer
---

**What.** Mount one `pre-commit` volume at the same absolute path in
every dev container (`PRE_COMMIT_HOME`, or the default
`~/.cache/pre-commit` when that resolves to the same path everywhere).
Never run `pre-commit gc` or `pre-commit clean` against the shared
store. Mixed pre-commit 4.x versions share it fine; pinning one version
is the conservative choice, not a requirement.

**Why.** Sharing is safe for normal use. `store.py` takes an
`exclusive_lock` (`flock`) on `<store>/.lock` for clones and env
installs; hook runs take no lock. Python hook envs are keyed per
interpreter (`py_env-python3.13` and `py_env-python3.14` coexist), and
the health check rebuilds an env whose interpreter changed. Live
(2026-11-21): 3.14 then 3.13 on one store passed, and so did a
concurrent run. pre-commit's own CI guidance: "pre-commit's cache
requires to be served from a constant location between the different
builds" ([Managing CI Caches](https://pre-commit.com/#managing-ci-caches)).

The maintenance commands are not safe. `pre-commit gc` deletes every
repo whose recorded config path it can't see, and a container can't see
the other containers' configs. Live, `gc` in one container removed the
other container's repos. `pre-commit clean` deletes the store without
taking the lock.

Mixed versions worked live: pre-commit 4.7.0, then 4.0.1, then 4.7.0
again took turns on one store (python:3.13, pre-commit-hooks v5.0.0),
all exit 0, and 4.0.1 reused the `py_env-python3.13` env 4.7.0 had
built. The store's database schema isn't versioned, though, so nothing
guards a future format change; that is why pinning stays the
conservative choice.

**How.**

```jsonc
{
  "mounts": ["source=pre-commit-cache,target=/home/vscode/.cache/pre-commit,type=volume"],
  "containerEnv": { "PRE_COMMIT_HOME": "/home/vscode/.cache/pre-commit" },
  "onCreateCommand": "sudo chown vscode:vscode /home/vscode/.cache /home/vscode/.cache/pre-commit"
}
```

To reclaim space, remove the whole volume (`docker volume rm
pre-commit-cache`) while no container uses it. The next hook run
rebuilds what it needs.

**When NOT to apply.** A store only one container ever uses (a
per-worktree volume) can run `gc` and `clean` freely.
