---
type: Best-Practice Rule
title: "Enforce `database/sql` hygiene: close `rows`, check `rows.Err()`, and bound the connection pool"
description: "Enforce `database/sql` hygiene: `defer rows.Close()`, check `rows.Err()`, and configure connection pool limits/lifetimes."
tags: [sql, resource-limits]
x-bp-when: sql
---

**What.** On every `db.QueryContext` call, immediately `defer rows.Close()`
after checking the query error, and check `rows.Err()` after the `for
rows.Next()` loop finishes. On every `*sql.DB` pool at startup, explicitly
configure `SetMaxOpenConns`, `SetMaxIdleConns`, `SetConnMaxLifetime`, and
`SetConnMaxIdleTime` instead of leaving the unlimited defaults.

**Why.** Each open `*sql.Rows` holds a checked-out database connection until
either `rows.Next()` reaches EOF or `rows.Close()` runs; an early return on
`rows.Scan` error without `defer rows.Close()` leaks the connection permanently
until the pool exhausts and every query hangs. Skipping `rows.Err()` silently
truncates results when the network drops or the context cancels mid-iteration
(`rows.Next()` simply returns `false`). Meanwhile, `*sql.DB` defaults
`MaxOpenConns` to `0` (unlimited) and `MaxIdleConns` to `2`: a traffic spike
opens thousands of connections and overwhelms Postgres (`too many clients`),
while idle connections stay open forever past server/proxy timeouts.

**How.**

```go
db, err := sql.Open("pgx", dsn)
if err != nil {
	return err
}
db.SetMaxOpenConns(25)
db.SetMaxIdleConns(10)
db.SetConnMaxLifetime(30 * time.Minute)
db.SetConnMaxIdleTime(5 * time.Minute)
```

```go
rows, err := db.QueryContext(ctx, "SELECT id, email FROM users WHERE org_id = $1", orgID)
if err != nil {
	return nil, fmt.Errorf("list users: %w", err)
}
defer rows.Close()

var users []User
for rows.Next() {
	var u User
	if err := rows.Scan(&u.ID, &u.Email); err != nil {
		return nil, fmt.Errorf("scan user: %w", err)
	}
	users = append(users, u)
}
if err := rows.Err(); err != nil {
	return nil, fmt.Errorf("iterate users: %w", err)
}
```

**When NOT to apply.** `db.QueryRowContext(...).Scan(...)` closes its internal
rows automatically when `Scan` returns, so no separate `rows.Close()` is
needed (though you must always call `Scan`, or the connection leaks). For
SQLite in WAL mode, a dedicated writer pool typically sets
`SetMaxOpenConns(1)` to avoid `SQLITE_BUSY` contention, paired with a separate
read-only pool if needed. If using `pgxpool.Pool` directly instead of
`database/sql`, configure the equivalent `pgxpool.Config` fields
(`MaxConns`, `MinConns`, `MaxConnLifetime`, `MaxConnIdleTime`) and still
always close `pgx.Rows` and check `rows.Err()`.
