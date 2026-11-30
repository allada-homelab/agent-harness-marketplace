---
type: Best-Practice Rule
title: End branches over enums, `Literal`s and unions with `assert_never`
description: End `match`/`if` chains over enums, `Literal`s and unions with `assert_never(x)`, and enable pyright `reportMatchNotExhaustive` or mypy `exhaustive-match`, so a new member is a type error.
tags: [typing, error-handling]
x-bp-requires: python>=3.11 or typing-extensions>=4.1
---

**What.** A `match` or `if`/`elif` chain that handles each member of an
enum, each value of a `Literal` or each type in a union ends with
`case _: assert_never(x)` (or `else: assert_never(x)`). Also turn on
the checker's own match-exhaustiveness check. On pyright/basedpyright
that is `reportMatchNotExhaustive`, on in `"strict"`. On mypy it is the
`exhaustive-match` error code.

**Why.** Without it, a new enum member can fall through unnoticed,
for example in a branch that only has side effects and returns `None`.
With it, the checker reports the gap. After adding `Op.MUL` to the enum below,
basedpyright 1.40.2 reports `Argument of type "Literal[Op.MUL]" cannot
be assigned to parameter "arg" of type "Never" in function
"assert_never"`. If the line is reached at runtime anyway (untyped
caller, bad cast), it raises. On 3.15.2, `assert_never(1)` raises
`AssertionError: Expected code to be unreachable, but got: 1`. The
match-level checks catch a `match` with no default arm. mypy 2.4.1
`--enable-error-code exhaustive-match`: `Match statement has unhandled
case for values of type "Literal[Op.SUB]"`. basedpyright strict: `Cases
within match statement do not exhaustively handle all values`.

**How.**

```python
import enum
from typing import Literal, assert_never   # before 3.11: from typing_extensions

class Op(enum.Enum):
    ADD = 1
    SUB = 2

def calculate(left: int, op: Op, right: int) -> int:
    match op:
        case Op.ADD:
            return left + right
        case Op.SUB:
            return left - right
        case _:
            assert_never(op)

def label(mode: Literal["r", "w"]) -> str:
    if mode == "r":
        return "read"
    elif mode == "w":
        return "write"
    else:
        assert_never(mode)
```

```toml
[tool.mypy]
enable_error_code = ["exhaustive-match"]
```

**When NOT to apply.** Code that is unreachable but that the checker
cannot prove unreachable, such as the line after an infinite
`itertools.count()` loop. There, `assert_never` is a type error. Write
`assert False, "unreachable"` or raise instead ([typing guide:
unreachable code](https://typing.python.org/en/latest/guides/unreachable.html)).
Also leave out a `match` that is meant to handle only some cases. Give
it an explicit `case _: pass`.
