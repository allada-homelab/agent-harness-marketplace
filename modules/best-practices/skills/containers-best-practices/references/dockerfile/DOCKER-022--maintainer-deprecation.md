---
type: Best-Practice Rule
title: Replace `MAINTAINER` with `LABEL`
description: Replace deprecated `MAINTAINER` (flagged by the `MaintainerDeprecated` check) with `LABEL org.opencontainers.image.authors=...` / `.vendor=...`.
tags: [deprecation, documentation]
x-bp-when: dockerfile
---

**What.** The `MAINTAINER` instruction is
[deprecated](https://docs.docker.com/reference/dockerfile/#maintainer-deprecated).
Use OCI-standard labels instead:

```dockerfile
LABEL org.opencontainers.image.authors="Jane Smith <jane@example.com>"
```

**Why.** The reference calls `LABEL` "a much more flexible version" of
`MAINTAINER` that "you should use instead", and the `MaintainerDeprecated`
build check flags it
([MaintainerDeprecated](https://docs.docker.com/reference/build-checks/maintainer-deprecated/)).
Neither instruction adds a filesystem layer (`docker history` shows both
as `0B`), so the cost is not size but metadata:

- **Tooling alignment.** OCI image-spec labels (`org.opencontainers.image.*`) are read by registries (GitHub Container Registry uses `org.opencontainers.image.source` to link image → repo), security scanners (Trivy reports the maintainer from the OCI label, not `MAINTAINER`), and SBOM tools. `MAINTAINER` is ignored by all of them.

The directive still works — Docker hasn't removed it — but it produces
a deprecation warning and provides no value over `LABEL`.

**How.** Replace and expand:

```dockerfile
# bad — deprecated, no tooling reads it
MAINTAINER Jane Smith <jane@example.com>
```

```dockerfile
# good — OCI-standard labels (see DOCKER-023 for the full set)
LABEL org.opencontainers.image.authors="Jane Smith <jane@example.com>"
LABEL org.opencontainers.image.source="https://github.com/myorg/myapp"
LABEL org.opencontainers.image.licenses="Apache-2.0"
```

For ownership in a team context, `org.opencontainers.image.vendor` is
the conventional choice (`org.opencontainers.image.authors` is for
*author* identity; vendor is for *publisher* organization).

**When NOT to apply.** Never. `MAINTAINER` has no remaining use case
worth defending.
