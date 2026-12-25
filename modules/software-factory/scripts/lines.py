"""Three lines in the text of a pull request (PR) say what it still needs from its owner:

  Asks: <question>          the user answers it before it lands
  After: <PR>               it lands after that one; `After: <PR> live`: once that one runs
  Then: <command or step>   somebody still has to do this after the merge

Each starts a line of its own, which may be a list item or bold, and goes on in the lines below it until one that is
empty or begins something else (ELSE). In a code block or a quote it is only text, and so is one that is ticked off:
`- [x] Then: …`. Whoever wrote the text wrote the line, so it can hold back or ask, never allow."""
import re

import names

# What stands in front may be any marks but those of a quote or of code.
LINE = re.compile(r"([^\w>`]*(?:\d+[.)][^\w>`]*)?)(Asks|After|Then|Before)[*_]*:[*_]*(.*)", re.I)
# What begins something else below such a line, beside a code block: a heading, a quote, a comment, a list item, or a
# line with a word of its own in front, such as `Verified by: …`.
ELSE = re.compile(r"\s*(?:$|#{1,6}\s|>|<!--|(?:[-*+]|\d+[.)])(?:\s|$)"
                  r"|[*_]{0,3}[A-Z][\w-]*(?: [\w-]+){0,2}[*_]{0,3}:[*_]{0,3}(?:\s|$))")
FENCE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)*(`{3,}(?!.*`)|~{3,})")
PR = re.compile(rf"{names.PULL.pattern}(?:[/?#][^\s,<>()\[\]]*)?|(?:([\w.-]+)/)?([\w.-]+)?#(\d+)", re.I)
EMPTY = "see its text"


def _found(body):
    """(place in `parts`, match, what it says) of each such line, and `parts`: the text cut into its lines and what ends
    each."""
    parts = re.split(r"(\r\n?|\n)", body)
    outside, block, fence = [], [], ""
    for i in range(0, len(parts), 2):
        if fence:
            block.append(i)
            if re.fullmatch(rf"\s*{fence}[`~]*\s*", parts[i]):
                block, fence = [], ""
        elif m := FENCE.match(parts[i]):
            fence = m[1]
        else:
            outside.append(i)
    # When in doubt a line counts: a block that nobody closed hides nothing.
    found, text = [], {*outside, *block}
    for i in outside + block:
        if m := LINE.match(parts[i]):
            said, below = [m[3]], i + 2
            while below in text and not ELSE.match(parts[below]) and not LINE.match(parts[below]):
                said.append(parts[below])
                below += 2
            found.append((i, m, _text(" ".join(line.strip() for line in said))))
    return found, parts


def _text(said):
    """The same as one line, whatever is in it."""
    text = "".join(c if c.isprintable() else " " for c in said).strip()
    return re.sub(r"^`([^`]+)`$", r"\1", text) or EMPTY


def _prs(text, repo):
    """The addresses of the PRs that a line `After:` in a PR of `repo` names, and the words beside them."""
    owner, name = repo.split("/")
    urls = [f"https://github.com/{m[1] or f'{m[3] or owner}/{m[4] or name}'}/pull/{m[2] or m[5]}"
            for m in PR.finditer(text)]
    return list(dict.fromkeys(urls)), set(re.findall(r"\w+", PR.sub(" ", text).lower()))


def read(body, repo):
    """What the text of a PR of `repo` says. `asks`: its questions. `after`: the PRs it lands after, each with its
    `url`, the whole `line`, and whether that one has to be `live`. `then`: its steps. `holds`: the lines that hold it
    back, so that a new one can be told."""
    said = [(m[2].capitalize(), text) for _, m, text in _found(body)[0]]
    asks, after, holds = [], [], []
    for word, text in said:
        line = f"{word}: {text}"
        prs, others = _prs(text, repo) if word == "After" else ([], set())
        after += [{"url": url, "line": line, "live": "live" in others} for url in prs]
        if word == "Asks":
            asks.append(text)
        elif word == "After" and "Before" not in dict(said) and (not prs or others - {"and", "is", "live"}):
            asks.append(line)   # no program can tell whether that has happened. Beside `Before:` it only compares
        elif not prs:
            continue
        holds.append(line)
    return {"asks": asks, "after": after, "then": [text for word, text in said if word == "Then"], "holds": holds}


def asked(questions):
    """The questions of a PR's text, as its row says them."""
    quoted = [f'"{question}"' for question in questions]
    return f"asks you: {' and '.join(quoted)}"


def before(pr):
    """The names of those that land before a PR, with the same yes or an earlier one: the one below it in a stack and
    those that its text names. `after` as `my_prs` leaves it."""
    return [ref for ref in (pr["onto"], *(one["ref"] for one in pr["after"] if not one["live"])) if ref]


def held_up(ready):
    """{name: those it waits for} of the PRs among `ready`, {name: what `before` says of it}, that can't land yet all
    the same: one that lands after another waits when that one does."""
    found = {}
    while more := {ref: late for ref, first in ready.items() if ref not in found
                   and (late := [other for other in first if other not in ready or other in found])}:
        found |= more
    return found


def runs_first(pr):
    """What the row says of those that have to run before it lands, or ""."""
    refs = [one["ref"] for one in pr["after"] if one["live"]]
    return f"lands once {' and '.join(refs)} run{'' if refs[1:] else 's'}" if refs else ""


def tick(body, step):
    """The text with this step ticked off."""
    found, parts = _found(body)
    for i, m, text in found:
        if m[2].lower() == "then" and text == step:
            indent, bold = re.match(r"\s*", m[1])[0], re.search(r"[*_]*$", m[1])[0]
            parts[i] = f"{indent}- [x] {bold}{parts[i][m.start(2):]}"
    return "".join(parts)


def code(step):
    """A step as it is written: Markdown would hide a comment in it, or where a link leads."""
    ticks = "`" * (max(map(len, re.findall("`+", step)), default=0) + 1)
    return f"{ticks} {step} {ticks}" if ticks[1:] else f"`{step}`"
