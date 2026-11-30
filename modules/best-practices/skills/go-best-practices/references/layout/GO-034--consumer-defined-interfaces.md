---
type: Best-Practice Rule
title: Accept small consumer-defined interfaces; return concrete structs
description: Accept small consumer-defined interfaces; return concrete structs.
tags: [testing]
---

**What.** Define interfaces in the *consuming* package (where they are used),
keep them small (typically 1–3 methods), and have constructors and functions
return concrete types (`*Store`, `*Client`), not interfaces.

**Why.** Producer-side "Java-style" interfaces (`type UserService interface`
with 15 methods defined right next to `type userService struct`) couple every
caller to methods it doesn't use, force giant mocks in tests, and hide
concrete methods (like `Close()` or `io.WriterTo` optimizations) behind an
unnecessary indirection. Because Go interfaces are satisfied implicitly, the
caller can declare the exact one- or two-method interface it actually needs
without touching the implementation package — making unit testing trivial and
keeping dependencies decoupled.

**How.**

```go
// Package store (producer): returns a concrete type, no premature interface.
package store

func New(db *sql.DB) *Store { return &Store{db: db} }
func (s *Store) FindUser(ctx context.Context, id int64) (*User, error) { ... }
func (s *Store) SaveUser(ctx context.Context, u *User) error           { ... }
```

```go
// Package handler (consumer): defines only the narrow behavior it calls.
package handler

type userFinder interface {
	FindUser(ctx context.Context, id int64) (*store.User, error)
}

func NewGetUser(users userFinder) http.Handler { ... }
```

**When NOT to apply.** Returning an interface is right when the whole point
of the API is polymorphism or hiding multiple concrete implementations behind
one contract — `error`, `io.Reader`, `http.Handler`, `fs.FS`, `hash.Hash`, or
a plugin registry where callers genuinely receive different runtime types.
Don't create a one-method interface for a single concrete dependency that is
never mocked or swapped either; pass the concrete type until a second
implementation or test boundary justifies the abstraction.
