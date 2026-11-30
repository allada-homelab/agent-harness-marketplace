---
type: Best-Practice Rule
title: "`filterwarnings`: `\"error\"` first, narrow ignores after; never `--disable-warnings`"
description: "`filterwarnings` lists `\"error\"` first and narrow ignores after (the last matching entry wins); never `--disable-warnings`. On pytest 9.1+, ratchet with `max_warnings` until `\"error\"` is feasible."
tags: [testing, deprecation]
x-bp-when: pytest
---

**What.** pytest config sets `filterwarnings` with `"error"` first,
then narrow ignores (category plus module, or a message regex). Silence
third-party deprecations with these narrow filters. Never put
`--disable-warnings` in `addopts` or CI. When `"error"` is not yet
feasible, on pytest 9.1+, set `max_warnings` to today's count and
lower it as warnings get fixed.

**Why.**

1. **The last matching entry wins.** "When a warning matches more than one option in the list, the action for the last matching option is performed" ([capture warnings](https://docs.pytest.org/en/stable/how-to/capture-warnings.html#controlling-warnings)). An `"error"` placed after the ignores overrides them. On pytest 9.2.0, `["ignore::UserWarning", "error"]` failed a test that emits a `UserWarning`. `["error", "ignore::UserWarning"]` passed it.
2. **`--disable-warnings` hides the warnings summary entirely.** pytest documents it as "not recommended". A dependency's `DeprecationWarning` then goes unseen until the release that removes the API breaks the suite.
3. **`max_warnings` ratchets without a big-bang fix.** If the tests pass but the warning count is over the threshold, pytest exits with code 6. On pytest 9.2.0 with `max_warnings = 0` and one warning, it printed `Tests pass, but maximum allowed warnings exceeded: 1 > 0`, rc=6. Filtered warnings do not count.

**How.**

```toml
[tool.pytest.ini_options]
filterwarnings = [
  "error",
  "ignore::DeprecationWarning:botocore.*",
  'ignore:function ham\(\) is deprecated:DeprecationWarning',
]
```

```toml
# pytest 9.1+, while "error" is not yet feasible
[tool.pytest]
max_warnings = 37
```

**When NOT to apply.** A suite that handles warnings in an external
system and turns off the plugin with `-p no:warnings`. `max_warnings`
needs pytest 9.1 or newer. On older pytest, use the narrow ignores alone.
