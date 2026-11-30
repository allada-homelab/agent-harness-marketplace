---
type: Best-Practice Rule
title: Use `tmp_path` / `tmp_path_factory`, not `tmpdir`; enforce with `-p no:legacypath`
description: Use `tmp_path` / `tmp_path_factory`, not the legacy `tmpdir` / `tmpdir_factory`; add `-p no:legacypath` to `addopts` so stray uses fail.
tags: [testing, filesystem]
x-bp-when: pytest
---

**What.** Tests use `tmp_path` and `tmp_path_factory`, which give
`pathlib.Path`. They do not use `tmpdir` and `tmpdir_factory`, which
give legacy `py.path.local` objects from the `legacypath` plugin. Add
`-p no:legacypath` to `addopts` so any remaining use fails.

**Why.** pytest's docs say "these days, it is preferred to use
`tmp_path` and `tmp_path_factory`", and suggest disabling the
`legacypath` plugin to modernize old code bases
([tmp_path](https://docs.pytest.org/en/stable/how-to/tmp_path.html)).
`py.path.local` is a different API from `pathlib`, so code that mixes
the two needs conversions everywhere. The plugin flag turns any stray
use into an error. On pytest 9.2.0, `-p no:legacypath` failed a
`tmpdir` test with `fixture 'tmpdir' not found`, rc=1.

**How.**

```toml
[tool.pytest.ini_options]
addopts = ["-p", "no:legacypath"]
```

```python
def test_writes_report(tmp_path):
    out = tmp_path / "report.json"
    write_report(out)
    assert out.read_text().startswith("{")

@pytest.fixture(scope="session")
def corpus(tmp_path_factory):
    return build_corpus(tmp_path_factory.mktemp("corpus"))
```

**When NOT to apply.** Keep the `-p no:legacypath` flag off while a
plugin you depend on still requests `tmpdir`. Migrate your own tests
anyway.
