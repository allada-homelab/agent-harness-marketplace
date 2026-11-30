---
type: Best-Practice Rule
title: Never build SQL by string concatenation or `fmt.Sprintf` — use placeholders
description: Never build SQL by concatenation or `fmt.Sprintf` — use parameterized placeholders.
tags: [sql, input-validation]
x-bp-when: sql
---

**What.** Parameterized queries only: `db.QueryRowContext(ctx, "SELECT ... WHERE id = $1", id)`.
The placeholder character is driver-specific — `$1`/`$2` for PostgreSQL
(`github.com/jackc/pgx/v5`), `?` for SQLite (`modernc.org/sqlite`) and MySQL
(`github.com/go-sql-driver/mysql`). User-controlled values go through
parameters, never into the query text.

**Why.** Concatenated SQL plus user input is the SQL-injection vector: one
quote in the input breaks out of the string literal and executes attacker
SQL. `database/sql` and `pgx` send parameter values separately from the query
text on the wire (the prepared-statement/extended-protocol path), so it is safe
by construction and also handles quoting, escaping, and type conversion
correctly.

**How.**

```go
rows, err := db.QueryContext(ctx,
	"SELECT name FROM users WHERE org_id = $1 AND active = $2",
	orgID, active,
)
if err != nil {
	return nil, fmt.Errorf("query users: %w", err)
}
defer rows.Close()

var names []string
for rows.Next() {
	var name string
	if err := rows.Scan(&name); err != nil {
		return nil, fmt.Errorf("scan user: %w", err)
	}
	names = append(names, name)
}
if err := rows.Err(); err != nil {
	return nil, fmt.Errorf("iterate users: %w", err)
}
```

**When NOT to apply.** Dynamic query *structure* — table names, sort columns,
`ORDER BY` directions — cannot use value placeholders, yet must still *not* be
interpolated from user input. Map caller input against a closed allow-list
(`map[string]string` or `switch` over an enum) and reject unknown values. A
query builder that keeps identifiers out of value positions is acceptable;
free-form string interpolation of untrusted input is never safe.
