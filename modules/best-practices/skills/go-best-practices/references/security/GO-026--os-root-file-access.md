---
type: Best-Practice Rule
title: Open externally supplied file names through `os.Root`, not `filepath.Join` + `os.Open`
description: Open externally supplied file names through `os.OpenRoot`/`os.Root` (and `http.FileServerFS(root.FS())`), not `filepath.Join` + `os.Open`.
tags: [filesystem, input-validation]
x-bp-requires: go>=1.24
---

**What.** When a file name comes from outside the process (a request path,
an archive entry, an upload name, a manifest) and must stay inside one
directory, open the directory with `os.OpenRoot` and open, create, and
remove files through the `*os.Root` methods. `os.OpenInRoot(dir, name)`
does it for one file, and `http.FileServerFS(root.FS())` serves static
directories safely without symlink traversal. Don't confine a name with
`filepath.Join`, `filepath.IsLocal`, or `os.DirFS`.

**Why.** `filepath.Join(base, "../secret.txt")` happily leaves `base`, and a
symlink inside `base` leaves it without any `..` at all: `filepath.IsLocal`
returns `true` for a relative symlink pointing outside the root, and a
check-then-open guard (`EvalSymlinks` + `IsLocal`) still loses to a symlink
swapped in between (TOCTOU). `os.Root` resolves every path component inside
the open directory file descriptor, rejecting both `..` traversal and escaping
symlinks with no race window.

Source: <https://pkg.go.dev/os#Root> and <https://go.dev/blog/osroot>

**How.**

```go
root, err := os.OpenRoot(uploadDir)
if err != nil {
	return err
}
defer root.Close()

f, err := root.Open(name) // "../x" or an escaping symlink returns an error
if err != nil {
	return err
}
defer f.Close()
```

Serving static files safely over HTTP:

```go
// The handler reads through staticRoot on every request, so keep it open for
// the server's lifetime: close it after Shutdown returns, not with a defer in
// a route-setup function that returns before serving.
staticRoot, err := os.OpenRoot(staticDir)
if err != nil {
	return err
}

mux.Handle("GET /static/", http.StripPrefix("/static/", http.FileServerFS(staticRoot.FS())))
```

An archive extractor calls `root.Mkdir` / `root.Create` for each entry name
the same way.

**When NOT to apply.** The name is trusted, or the local user intentionally
picked the location (a CLI's `-o path`): the Go blog advises against `os.Root`
there. `os.Root` does not stop bind mounts, `/proc`, or device files, rejects
absolute symlinks, and on Unix `Root.Chmod`/`Chown`/`Chtimes` can race. It
does not replace validating the name's content (length, allowed characters).
