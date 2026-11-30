---
type: Best-Practice Rule
title: "`license` is an SPDX string (PEP 639); table form deprecated"
description: "`license` is an SPDX string (PEP 639): `license = \"MIT\"`, with explicit `license-files`, no `License ::` classifiers, and a PEP 639-capable backend floor in `[build-system] requires`. The `{text = \"MIT\"}` / `{file = \"LICENSE\"}` table forms are deprecated."
tags: [packaging, deprecation]
x-bp-when: packaged
x-bp-requires: hatchling>=1.27 or setuptools>=77.0.3 or flit-core>=3.12 or pdm-backend>=2.4 or poetry-core>=2.2 or uv-build>=0.7.19
---

**What.** Declare your project's license as an SPDX expression
string, list the license files explicitly in `license-files`, and
put a PEP 639-capable backend floor in `[build-system] requires`.
The old `{text = "MIT"}` and `{file = "LICENSE"}` table forms are
deprecated by PEP 639. When `license` is a string, drop any
`License ::` trove classifiers:

```toml
# RIGHT — PEP 639 SPDX string
[project]
license = "MIT"
license-files = ["LICENSE"]

# Also right — composite SPDX expression
[project]
license = "Apache-2.0 OR MIT"
license-files = ["LICENSE-APACHE", "LICENSE-MIT"]

# WRONG (deprecated)
[project]
license = {text = "MIT"}
license = {file = "LICENSE"}

# WRONG — deprecated classifier next to a license string
classifiers = ["License :: OSI Approved :: MIT License"]
```

**Why.** Three concrete failures:

1. **An older backend rejects the string form.** The [packaging guide](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/#license-and-license-files) lists the first PEP 639 release of each backend: hatchling 1.27.0, setuptools 77.0.3, flit-core 3.12, pdm-backend 2.4.0, poetry-core 2.2.0, uv-build 0.7.19. With `setuptools==75.0.0`, `license = "MIT"` fails the build with ``configuration error: `project.license` must be valid exactly by one definition (2 matches found)``; 77.0.3 builds it and writes `License-Expression: MIT`. A floor in `[build-system] requires` turns that into a clear resolver constraint.
2. **`License ::` classifiers are deprecated.** The [spec](https://packaging.python.org/en/latest/specifications/pyproject-toml/#pyproject-toml-classifiers) says build tools MAY raise an error when the `license` string and `License ::` classifiers are both used. hatchling 1.33 still builds such a project, so this is a spec rule and not something your current backend catches.
3. **License scanners (Snyk, FOSSA, Trivy) understand SPDX.** Composite expressions like `"Apache-2.0 OR MIT"` are machine-parseable; `{text = "MIT (with patent grant; see LICENSE)"}` is not. Auditors lose machine readability when you encode license logic in prose.

Set `license-files` explicitly. When it is absent, the spec lets each
tool decide which files to include, if any. The guide also says each
glob must match at least one file, but hatchling 1.33 built a wheel
with `license-files = ["NOPE*"]` and no error, so check the
`License-File:` lines in the built `METADATA` yourself.

For composite licenses, SPDX expressions support `AND`, `OR`, and
`WITH`:

```toml
license = "Apache-2.0 WITH LLVM-exception"
license = "(Apache-2.0 OR MIT) AND BSD-3-Clause"
```

**How.**

```toml
[build-system]
requires = ["hatchling>=1.27"]     # or setuptools>=77.0.3, etc.
build-backend = "hatchling.build"

# Simple
[project]
license = "MIT"
license-files = ["LICENSE"]

# Multi-file (e.g. dual-licensed)
[project]
license = "Apache-2.0 OR MIT"
license-files = ["LICENSE-APACHE", "LICENSE-MIT"]

# Glob (subset)
[project]
license = "BSD-3-Clause"
license-files = ["LICENSES/*"]
```

If you genuinely have a non-SPDX-listed license (custom EULA, etc.),
SPDX provides `LicenseRef-` for that:

```toml
license = "LicenseRef-MyCompany-Internal"
license-files = ["LICENSE"]
```

**When NOT to apply.** A project pinned to a backend older than the
floor above, which cannot take the string form. Raise the pin
instead of keeping the table form for long.
