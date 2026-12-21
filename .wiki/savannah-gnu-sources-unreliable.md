---
type: gotcha
title: GNU Savannah sources fail to fetch; cite coreutils via GitHub mirror
description: git.savannah.gnu.org fetches of bash or coreutils manuals return 301, 502 or 500; cite coreutils from its GitHub mirror and retry bash later, since bash has no GitHub mirror.
tags: [best-practices, sources]
generated: {by: okf-wiki/unknown, at: 2026-12-21T10:53:01Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-21T10:53:01Z, commit: 03c3cf2dea76}
sources:
  - {id: savannah-bash-cgit, resource: "https://git.savannah.gnu.org/cgit/bash.git/plain/doc/bashref.texi?h=bash-5.3 (observed 2026-12-21: 301 without -L; 11,553 lines with -L once)"}
  - {id: savannah-coreutils-502, resource: "Savannah cgit coreutils.git doc/coreutils.texi at v9.12 (observed 2026-12-21: HTTP 502 on four retries, 8 s apart)"}
  - {id: savannah-bash-git-500, resource: "https://git.savannah.gnu.org/git/bash.git (observed 2026-12-21: git ls-remote returned HTTP 500)"}
  - {id: github-coreutils-mirror, resource: "https://raw.githubusercontent.com/coreutils/coreutils/v9.12/doc/coreutils.texi (observed 2026-12-21: fetched first try; mktemp section byte-identical to Savannah v9.7)"}
---

# GNU Savannah sources fail to fetch; cite coreutils via GitHub mirror

## Symptom

Fetching GNU manual sources from Savannah fails in three ways. A `curl` of the cgit bash URL without `-L` saves a 7-line "301 Moved Permanently" page pointing at `cgit.git.savannah.gnu.org` [^savannah-bash-cgit]. The coreutils cgit URL returns 502 [^savannah-coreutils-502]. `git ls-remote https://git.savannah.gnu.org/git/bash.git` returns HTTP 500 [^savannah-bash-git-500].

## What fails

Savannah cgit is unreliable for this work: the bash fetch needed `-L` and worked only once, and coreutils at v9.12 returned 502 on every retry [^savannah-bash-cgit] [^savannah-coreutils-502]. The cause is unconfirmed; the 502 and 500 responses were not investigated further.

## What works

Cite coreutils through its official GitHub mirror, `github.com/coreutils/coreutils`, at a tag commit. The v9.12 `coreutils.texi` fetched on the first try, and its mktemp section matched Savannah's v9.7 byte for byte [^github-coreutils-mirror]. bash has no GitHub mirror: `github.com/bminor/bash` does not exist. For bash sources, retry the Savannah cgit URL with `curl -fsSL` later, or wait.

## Why

Observed 2026-12-21 while sourcing rules SH-041, SH-042 and SH-043 for the shell best-practices set. The GitHub mirror worked on the first try in that session. Whether the Savannah failures are transient or persistent is unconfirmed; re-check with `curl -sI` before relying on Savannah again.

## Verify

- none: no repo file configures or wraps GNU Savannah fetching; the claim is about external host behavior, and `upstream.json` pins GitHub repos only. Re-check by fetching the URLs in Sources.
