"""One `claude -p` call that can do nothing but answer, and who pays for it.

The reader (`mine.py`) and the judge (`mine_report.py`) both go through `ask`, so one set of rules
holds for isolation, usage limits, paid credits and broken answers.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass

EFFORT = "medium"
CALL_MINUTES = 30


@dataclass
class Answer:
    error: str = ""  # why there is none
    text: str = ""
    dollars: float = 0.0
    model: str = ""
    credits: bool = False  # this call was paid from usage credits, not the plan's own usage
    refused: bool = False  # by a usage limit, which refuses every call until it resets


def account() -> tuple[str, bool]:
    """(who pays for a call, True when it is a claude.ai plan)."""
    try:
        done = subprocess.run(["claude", "auth", "status"], capture_output=True, text=True,
                              timeout=60)
    except FileNotFoundError:
        raise SystemExit("no `claude` on PATH; dispatch readers instead (this skill's"
                         " \"Without `claude`\")") from None
    try:
        status = json.loads(done.stdout)
    except ValueError:
        raise SystemExit("`claude auth status` printed no JSON; update Claude Code") from None
    if not status.get("loggedIn"):
        raise SystemExit("`claude` is not logged in; run `claude auth login`")
    if status.get("authMethod") == "claude.ai" and status.get("subscriptionType"):
        return f"claude.ai login, {status['subscriptionType']} plan", True
    return (f"{status.get('apiKeySource') or status.get('authMethod')} on"
            f" {status.get('apiProvider')}, billed per token"), False


def printable(text: str) -> str:
    """Without the control characters a transcript or an answer can hold: a terminal obeys them."""
    return "".join(c for c in text if c.isprintable() or c == "\n")


def loads(text: str):
    """JSON, with `?` for half a surrogate pair, which sqlite and stdout refuse."""
    return json.loads(json.dumps(json.loads(text), ensure_ascii=False).encode("utf-8", "replace"))


def ask(model: str, system: str, text: str) -> Answer:
    """One model call that can do nothing but answer, and leaves no session behind."""
    # The cache would be written at twice the input price and never read. The watchdog makes
    # Claude Code wait for a usage limit to reset instead of saying so.
    env = {**os.environ, "DISABLE_PROMPT_CACHING": "1"}
    env.pop("CLAUDE_CODE_RETRY_WATCHDOG", None)
    with tempfile.TemporaryDirectory() as empty:
        try:
            done = subprocess.run(
                ["claude", "-p", "--model", model, "--effort", EFFORT, "--system-prompt", system,
                 "--tools", "", "--strict-mcp-config", "--setting-sources", "", "--safe-mode",
                 "--disable-slash-commands", "--no-session-persistence",
                 "--output-format", "stream-json", "--verbose"],
                input=text, capture_output=True, encoding="utf-8", errors="replace",
                timeout=CALL_MINUTES * 60, cwd=empty, env=env)
        except subprocess.TimeoutExpired:
            return Answer(error=f"no answer in {CALL_MINUTES} minutes")
    result, credits, rejected = None, False, False
    for line in done.stdout.split("\n"):  # splitlines() also splits inside a JSON string
        try:
            event = loads(line) if line.startswith("{") else {}
        except ValueError:  # cut off when the process died
            continue
        if event.get("type") == "result":
            result = event
        elif event.get("subtype") == "init":
            model = event.get("model", model)
        elif info := event.get("rate_limit_info"):
            credits |= bool(info.get("isUsingOverage"))
            rejected = info.get("status") == "rejected"
    if result is None:
        return Answer(error=printable(done.stderr.strip()[-500:])
                      or f"exit {done.returncode}, no result")
    failed, text = bool(result.get("is_error")), result.get("result") or ""
    return Answer(error=printable(text or result.get("subtype") or "failed") if failed else "",
                  text="" if failed else text, dollars=result.get("total_cost_usd") or 0.0,
                  model=model, credits=credits, refused=failed and rejected)


def stopped(answer: Answer, allow_paid: bool) -> str:
    """Why no other call may follow this one; empty when one may."""
    if answer.refused:
        return "the usage limit is reached"
    if answer.credits and not allow_paid:
        return ("that call used paid usage credits: the plan's own usage is spent."
                " --allow-paid goes on")
    return ""


def answered(text: str) -> dict:
    """The JSON object an answer holds, whatever stands around it; empty when it holds none."""
    try:
        found = loads(text[text.index("{"):text.rindex("}") + 1])
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def short(value, limit: int, default: str = "") -> str:
    return (value.strip()[:limit] if isinstance(value, str) else "") or default
