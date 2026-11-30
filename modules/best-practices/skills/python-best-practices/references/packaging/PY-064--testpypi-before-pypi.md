---
type: Best-Practice Rule
title: Verify on TestPyPI before publishing to PyPI
description: Upload to TestPyPI once per release or release candidate (via named `[[tool.uv.index]]` + `uv publish --index testpypi`, `UVP-087`, or `gh-action-pypi-publish`) to catch metadata/README issues before PyPI.
tags: [publishing, testing]
x-bp-when: publish
---

**What.** Every new package — first release, or any release where
you suspect metadata might be wrong — uploads to TestPyPI first to
catch issues that only surface server-side.

```yaml
# .github/workflows/publish.yml — TestPyPI step
publish-testpypi:
  steps:
    - uses: pypa/gh-action-pypi-publish@<sha>
      with:
        repository-url: https://test.pypi.org/legacy/

# Then manually verify the rendered page:
# https://test.pypi.org/project/my-package/<VERSION>/
```

**Why.** PyPI is one-shot: you cannot overwrite a released version.
If your wheel uploads with a broken README that PyPI fails to
render, you can yank (hide) the release but can't *replace* it with
the same version number. You have to bump to v1.2.4, re-release,
and live with v1.2.3 forever in your registry history.

TestPyPI rendering catches most of these:

- README markdown that doesn't render server-side (PyPI uses a stricter renderer than GitHub).
- Missing `Description-Content-Type` causing the README to display as raw markdown.
- Missing `Project-URL` entries — the sidebar is blank, "looks abandoned."
- Classifier typos — pages list "Unknown" instead of "Production/Stable."
- License-file packaging issues (LICENSE not bundled in sdist).
- Wheel filename or platform-tag mistakes.

**How.**

```bash
# Build
rm -rf dist/
uv build

# Upload to TestPyPI
uv publish --publish-url https://test.pypi.org/legacy/ dist/*
# or:
twine upload --repository testpypi dist/*

# Manually verify
open https://test.pypi.org/project/my-package/

# Install from TestPyPI to confirm it imports cleanly
pip install --index-url https://test.pypi.org/simple/ \
            --extra-index-url https://pypi.org/simple/ \
            my-package

# When happy, publish to real PyPI
uv publish dist/*
# or:
twine upload dist/*
```

For new projects, also register the package name on TestPyPI
first — names are reserved on a first-come-first-served basis on
each index, so confirm yours is available before announcing it.

Upload to TestPyPI once per release or release candidate, not on
every push to a busy branch. The
[PyPA publishing guide](https://packaging.python.org/en/latest/guides/publishing-package-distribution-releases-using-github-actions-ci-cd-workflows/)
warns that uploading every push can exceed the PyPI project size
limit. To check the pipeline on every commit, run a PyPI-compatible
server such as `pypiserver` inside CI and upload to that.

**When NOT to apply.** Subsequent patch releases of a long-stable
package where you're only changing code, not metadata, and the
release pipeline is well-tested. The TestPyPI step is most
valuable for new packages and metadata changes. Even then, the
cost is low (one extra CI job); leaving the per-release TestPyPI
upload in the pipeline permanently is fine.
