---
type: Best-Practice Rule
title: Don't drop `defer` close or commit errors on writes; combine with `errors.Join`
description: Don't drop `defer` close or commit errors on writes; combine primary and cleanup errors with `errors.Join`.
tags: [error-handling, filesystem]
---

**What.** Whenever a function writes to a file, compressor, archive, network
stream, or database transaction, check the error returned by `Close()` /
`Flush()` / `Commit()` instead of writing a bare `defer f.Close()`. Use a
named error return and combine primary and cleanup errors with `errors.Join`.

**Why.** For writable handles (`*os.File`, `gzip.Writer`, `tar.Writer`,
`bufio.Writer`), `Write` often buffers in userspace or kernel page cache, and
the real failure — `ENOSPC` (disk full), NFS stale handle, broken pipe, or
final checksum/footer write failure — surfaces only on `Close()`. A bare
`defer f.Close()` silently discards that error, leaving the caller believing
the write succeeded while a truncated or corrupt file sits on disk. Conversely,
overwriting `err = f.Close()` clobbers an earlier write error if `Close`
succeeds (or masks the write error if `Close` also fails); `errors.Join`
preserves both.

**How.**

```go
func writeReport(path string, data []byte) (err error) {
	f, err := os.Create(path)
	if err != nil {
		return fmt.Errorf("create report: %w", err)
	}
	defer func() {
		err = errors.Join(err, f.Close())
	}()

	if _, err := f.Write(data); err != nil {
		return fmt.Errorf("write report: %w", err)
	}
	if err := f.Sync(); err != nil {
		return fmt.Errorf("sync report: %w", err)
	}
	return nil
}
```

For database transactions, pair `defer tx.Rollback()` (which is a no-op once
committed, returning `sql.ErrTxDone`) with an explicit `if err := tx.Commit();
err != nil { return ... }` at the end of the function.

**When NOT to apply.** Read-only handles (`os.Open`, `resp.Body`, `sql.Rows`)
do not flush pending writes on `Close()`; `defer f.Close()` (or `defer
rows.Close()` paired with checking `rows.Err()` per GO-035) is idiomatic and
clean there.
