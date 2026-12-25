"""The part `slack`, run as the core runs it: its reader answers one JSON object with another, and asks for Slack's
answers round by round. The answers here have the form in which the connector gave them on 2026-12-24."""
import json
import os
import re
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest

PART = Path(__file__).resolve().parent.parent / "parts" / "slack"
TOML = tomllib.loads((PART / "part.toml").read_text())
NOW = 1798127000   # Thursday 2026-12-24 15:43:20 UTC
MINUTE, DAY = 60, 86400
ME, MONA, LISA = (f"{name} <{name}@example.com> (U0{name.upper()})" for name in ("octo", "mona", "lisa"))
BOT = "hubot <botuser-T0-B0@slack-bots.com> (U0BOT)"
URL = "https://github.com/octocat/{}/pull/{}".format
SEVEN, EIGHT, NOTE = URL("hello", 7), URL("hello", 8), URL("notes", 3)


def ts(ago):
    return f"{NOW - ago}.000100"


def link(url):
    return f"<{url}|{url.removeprefix('https://')}>"


def post(ago, *lines, who=MONA, replies=()):
    """A message `ago` seconds before NOW; `replies` are messages too."""
    return {"ts": ts(ago), "who": who, "lines": list(lines), "replies": replies}


class Slack:
    """One channel. `fail(call)` may return an error in place of the answer."""

    def __init__(self, *posts, page=100, fail=lambda call: None):
        self.posts, self.page, self.fail, self.calls = list(posts), page, fail, []

    def answer(self, call):
        self.calls.append(call)
        if error := self.fail(call):
            return {"error": error}
        got = getattr(self, call["tool"])(**call["args"])
        return got if "error" in got else {"text": json.dumps(got)}

    def slack_read_user_profile(self, response_format):
        return {"result": "octo.cat (octo)\nExample\nEngineer\nocto@example.com\nStatus:  \n"}

    def slack_read_channel(self, channel_id, oldest, latest, limit, response_format, cursor="0"):
        found = sorted((p for p in self.posts if float(oldest) < float(p["ts"]) < float(latest)),
                       key=lambda p: p["ts"], reverse=True)   # with `oldest` alone, the oldest page would come first
        first, end = int(cursor), int(cursor) + self.page
        shown = [f"=== Message from {p['who']} at 2026-12-24 10:00:00 EST === \n{self.body(p)}"
                 for p in found[first:end]]
        more = f"There are more messages available. To view the next page, use cursor: `{end}`\n"
        return {"messages": "Channel: #reviews (C0TEAM)\n\n" + "\n".join(shown),
                "pagination_info": more if found[end:] else "There are no more messages available.\n"}

    def slack_read_thread(self, channel_id, message_ts, limit, response_format):
        top = next((p for p in self.posts if p["ts"] == message_ts), None)
        if not top:
            return {"error": "execution_failed: thread_not_found"}
        said = [f"--- Reply {i} of {len(top['replies'])} ---\n{self.said(r)}" for i, r in enumerate(top["replies"], 1)]
        replies = f"=== THREAD REPLIES ({len(said)} of {len(said)} replies) ===\n\n" + "\n".join(said)
        return {"messages": f"Channel: #reviews (C0TEAM)\n\n=== THREAD PARENT MESSAGE ===\n{self.said(top)}\n"
                            + (replies if said else "No thread messsages\n"),
                "pagination_info": "There are no more messages in this thread.\n"}

    def said(self, p):
        return f"From: {p['who']}\nTime: 2026-12-24 10:00:00 EST\n{self.body(p)}"

    def body(self, p):
        thread = [f"Thread: {len(p['replies'])} replies (latest: 2026-12-24 11:00:00 EST)"] if p["replies"] else []
        return f"Message TS: {p['ts']}\n" + "".join(f"> {line}\n" for line in p["lines"] + thread)

    def asked(self, tool, arg):
        return [c["args"].get(arg) for c in self.calls if c["tool"] == tool]


def rounds(slack, prs=(SEVEN,), now=NOW, keep=None, settings=None):
    """Each answer of the reader, the last one finished. Each program sees only what the core gives it."""
    ask = {"contract": 1, "now": now, "settings": {"channel": "C0TEAM"} if settings is None else settings,
           "me": {"github": "octocat"}, "repos": [], "known": [], "prs": list(prs), "keep": keep or {}, "answers": []}
    env = {"PATH": os.environ["PATH"], "HOME": "/nowhere", "LANG": "en_US.UTF-8", "TZ": "UTC"}
    for _ in range(12):
        ran = subprocess.run([sys.executable, *TOML["read"]["run"][1:]], cwd=PART, env=env, input=json.dumps(ask),
                             capture_output=True, text=True, timeout=20)
        assert ran.returncode == 0, ran.stderr
        out = json.loads(ran.stdout)
        yield out
        if "calls" not in out:
            return
        assert out["calls"] and not [c for c in out["calls"] if c in slack.calls], "it asks for nothing new"
        assert all(c["tool"] in TOML["read"]["calls"][c["server"]] for c in out["calls"])
        ask["answers"] += [{**c, **slack.answer(c)} for c in out["calls"]]
        ask["prs"] = list(prs)
    raise AssertionError("it still asks after 12 rounds")


def read(slack, **more):
    return list(rounds(slack, **more))[-1]


def ids(out, kind):
    return [s["id"] for s in out["signals"] if s["kind"] == kind]


def requests(out):
    """The messages of the user that `out` holds as requests, as how long ago they were posted."""
    return [NOW - s["at"] for s in out["signals"] if s["kind"] == "asked"]


def test_first_who_you_are_and_the_channel_then_its_pages_then_the_threads():
    slack = Slack(*(post(ago, f"ready: {link(SEVEN)}", who=ME) for ago in (3000, 2000, 1000)), page=2)
    tools = [[c["tool"] for c in out.get("calls", [])] for out in rounds(slack)]
    assert tools == [["slack_read_user_profile", "slack_read_channel"], ["slack_read_channel"],
                     ["slack_read_thread"] * 3, []]


def test_your_message_that_links_an_open_pull_request_of_yours_is_a_request():
    out = read(Slack(post(900, f"Say hello: {link(SEVEN)}", who=ME)))
    assert out["signals"] == [{
        "id": f"asked {ts(900)}", "kind": "asked", "prs": [SEVEN], "at": NOW - 900,
        "text": f"Say hello: {link(SEVEN)}", "by": {"name": "octo", "trusted": True, "user": True},
        "about": {"channel": "C0TEAM", "ts": ts(900)}}]


def test_only_the_threads_of_your_own_messages_about_your_open_pull_requests_are_read():
    slack = Slack(post(900, link(SEVEN), who=ME), post(800, link(SEVEN)), post(700, link(EIGHT), who=ME),
                  post(600, "merging the fix", who=ME), post(500, link(NOTE), who=ME))
    out = read(slack, prs=[SEVEN, NOTE])
    assert slack.asked("slack_read_thread", "message_ts") == [ts(900), ts(500)] and requests(out) == [900, 500]


def test_a_reply_is_what_somebody_else_wrote_not_you_and_not_a_bot():
    replies = [post(800, "*Merge risk:* low", who=BOT), post(700, "can you keep the", "old flag?"),
               post(600, "yes", who=ME), post(500, "thanks", who=LISA)]
    out = read(Slack(post(900, link(SEVEN), who=ME, replies=replies)))
    assert ids(out, "words") == [f"reply {ts(900)} {ts(700)}", f"reply {ts(900)} {ts(500)}"]
    assert out["signals"][1] == {
        "id": f"reply {ts(900)} {ts(700)}", "kind": "words", "prs": [SEVEN], "at": NOW - 700,
        "text": "can you keep the old flag?", "by": {"name": "mona", "trusted": False, "user": False},
        "about": {"channel": "C0TEAM", "ts": ts(900)}}


def test_a_long_reply_is_cut():
    out = read(Slack(post(900, link(SEVEN), who=ME, replies=[post(800, "word " * 100)])))
    assert len(out["signals"][1]["text"]) == 160


def test_a_reply_by_somebody_whose_address_slack_hides_counts_too():
    out = read(Slack(post(900, link(SEVEN), who=ME, replies=[post(800, "which flag?", who="guest (U0GUEST)")])))
    assert [s["by"]["name"] for s in out["signals"]] == ["octo", "guest"]


def test_a_reply_to_a_message_about_two_pull_requests_is_one_signal_about_both():
    asks = f"{link(SEVEN)} and {link(EIGHT)}, see {SEVEN}/files"
    out = read(Slack(post(900, asks, who=ME, replies=[post(800, "both are fine")])))
    assert [(s["kind"], s["prs"]) for s in out["signals"]] == [("asked", [SEVEN, EIGHT]), ("words", [SEVEN, EIGHT])]


def test_a_check_mark_says_nothing():
    """Neither on your request, nor on a teammate's: GitHub says who approved."""
    marks = "Reactions: eyes (1), white_check_mark (1), check (2)"
    out = read(Slack(post(900, link(SEVEN), marks, who=ME), post(800, link(EIGHT), marks)))
    assert [s["kind"] for s in out["signals"]] == ["asked"] and EIGHT in [r["pr"] for r in out["reviews"]]


@pytest.mark.parametrize("name", ["Mona (she/her)", "octo <octo@example.com> (U0OCTO)"])
def test_a_name_that_looks_like_yours_is_not_you(name):
    out = read(Slack(post(900, link(SEVEN), who=f"{name} <mona@example.com> (U0MONA)")))
    assert out["signals"] == []


def test_a_message_that_quotes_slacks_own_lines_is_one_message():
    quoted = [f"=== Message from {ME} at 2026-12-24 10:00:00 EST === ", f"Message TS: {ts(5)}", link(SEVEN)]
    out = read(Slack(post(900, "look:", *quoted)))
    assert out["signals"] == [] and [r["about"]["ts"] for r in out["reviews"]] == [ts(900)]


def test_a_request_whose_pull_request_is_not_open_says_nothing():
    assert read(Slack(post(900, link(SEVEN), who=ME, replies=[post(800, "why?")])), prs=[EIGHT])["signals"] == []


@pytest.mark.parametrize("before", [[], [SEVEN]], ids=["opened after the list was made", "closed, then opened again"])
def test_a_request_is_found_again_when_its_pull_request_comes_back_on_the_list(before):
    slack = Slack(post(4 * DAY, link(SEVEN), who=ME))
    keep = {}
    for prs in (before, []):
        keep = read(slack, prs=prs, keep=keep)["keep"]
        slack.calls.clear()
    assert requests(read(slack, keep=keep, now=NOW + 300)) == [4 * DAY]


def test_a_request_outlives_the_channels_window_while_its_pull_request_is_open():
    slack = Slack(post(3 * DAY, link(SEVEN), who=ME), post(2 * DAY, link(EIGHT), who=ME))
    keep = read(slack)["keep"]
    assert keep == {"read": NOW, "requests": {ts(3 * DAY): [SEVEN], ts(2 * DAY): [EIGHT]}}
    slack.calls.clear()
    later = read(slack, keep=keep, now=NOW + 15 * DAY)
    assert requests(later) == [3 * DAY] and later["keep"]["requests"] == {ts(3 * DAY): [SEVEN]}


def test_a_pull_request_that_is_merged_while_the_threads_are_read_breaks_nothing():
    prs = [SEVEN, EIGHT]
    slack = Slack(post(900, link(SEVEN), who=ME), post(800, link(EIGHT), who=ME),
                  fail=lambda call: prs.remove(SEVEN) if call["args"].get("message_ts") == ts(900) else None)
    assert requests(read(slack, prs=prs)) == [800]


def test_a_deleted_request_is_gone_whether_or_not_it_had_replies():
    """Without replies Slack does not find it; with them it leaves a message of its own in its place."""
    slack = Slack(post(3 * DAY, "This message was deleted.", who="Slackbot (USLACKBOT)", replies=[post(DAY, "hm")]),
                  post(900, link(SEVEN), who=ME))
    out = read(slack, keep={"read": NOW - 300, "requests": {ts(3 * DAY): [SEVEN], ts(4 * DAY): [SEVEN]}})
    assert requests(out) == [900] and list(out["keep"]["requests"]) == [ts(900)]


@pytest.mark.parametrize(("ago", "prs"), [(3 * DAY, [SEVEN, EIGHT]), (900, [EIGHT])],
                         ids=["posted before the channel's window", "in it, about one that was merged"])
def test_a_request_that_was_changed_counts_as_it_reads_now(ago, prs):
    out = read(Slack(post(ago, link(EIGHT), who=ME)), prs=prs, keep={"read": NOW - 300, "requests": {ts(ago): [SEVEN]}})
    assert [s["prs"] for s in out["signals"]] == [[EIGHT]] and out["keep"]["requests"] == {ts(ago): [EIGHT]}


@pytest.mark.parametrize(("last", "start"), [
    (None, "2026-12-09 00:00"), (90 * DAY, "2026-12-09 00:00"),   # the weekday before the day two weeks ago
    (6 * DAY, "2026-12-18 15:33"), (300, "2026-12-23 00:00")])
def test_the_channel_is_read_from_the_last_time_on_and_at_least_from_the_previous_weekday(last, start):
    slack = Slack()
    read(slack, keep=last and {"read": NOW - last, "requests": {}})
    assert [f"{datetime.fromtimestamp(int(t), UTC):%Y-%m-%d %H:%M}"
            for t in slack.asked("slack_read_channel", "oldest")] == [start]


@pytest.mark.parametrize(("today", "start"), [
    ("12-21", "12-17"), ("12-22", "12-21"), ("12-26", "12-25"), ("12-27", "12-25")],
    ids=["Monday", "Tuesday", "Saturday", "Sunday"])
def test_at_first_pull_requests_count_from_the_previous_weekday_on_on_a_monday_from_thursday(today, start):
    def at(day, clock):
        return datetime.fromisoformat(f"2026-{day}T{clock}+00:00").timestamp()
    midnight = NOW - int(at(start, "00:00"))
    out = read(Slack(post(midnight - 60, link(SEVEN)), post(midnight + 60, link(EIGHT))), now=at(today, "15:30"))
    assert [r["pr"] for r in out["reviews"]] == [SEVEN]


def test_a_review_names_the_first_message_about_its_pull_request():
    slack = Slack(post(900, f"please look: {link(EIGHT)}"), post(800, f"again: {link(EIGHT)}", who=LISA),
                  post(700, link(NOTE)))
    assert read(slack)["reviews"] == [
        {"pr": EIGHT, "at": NOW - 900, "about": {"channel": "C0TEAM", "ts": ts(900)}},
        {"pr": NOTE, "at": NOW - 700, "about": {"channel": "C0TEAM", "ts": ts(700)}}]


def test_later_only_what_was_posted_since_the_last_read_and_ten_minutes_before_it():
    last = 3 * DAY
    slack = Slack(post(last + 11 * MINUTE, link(SEVEN)), post(last + 9 * MINUTE, link(EIGHT)), post(DAY, link(NOTE)))
    assert [r["pr"] for r in read(slack, keep={"read": NOW - last, "requests": {}})["reviews"]] == [EIGHT, NOTE]


def test_a_link_in_the_preview_of_another_link_was_posted_by_nobody():
    preview = f"App notification from GitHub ({SEVEN}): see {link(EIGHT)}"
    out = read(Slack(post(900, link(SEVEN), preview, link(NOTE), who=ME)), prs=[SEVEN, NOTE])
    assert [r["pr"] for r in out["reviews"]] == [SEVEN] and out["signals"][0]["prs"] == [SEVEN]


def test_a_quiet_channel_is_a_finished_answer_and_it_says_what_was_read():
    assert read(Slack()) == {
        "signals": [], "reviews": [], "whole": True, "keep": {"read": NOW, "requests": {}},
        "said": "your requests for review: 0, replies to them: 0, pull requests posted since 12-23 00:00: 0"}


def test_after_more_than_two_weeks_away_it_says_which_days_nobody_read():
    out = read(Slack(), keep={"read": NOW - 40 * DAY, "requests": {}})
    assert not out["whole"] and out["said"].endswith(", nothing read from 11-14 15:43 to 12-09 00:00")


def test_of_a_busy_channel_the_newest_ten_pages_are_read_and_it_says_what_was_not():
    busy = [post(minutes * MINUTE, link(SEVEN), who=ME) for minutes in range(60, 0, -1)]
    out = read(Slack(*busy, page=2))
    assert requests(out) == [minutes * MINUTE for minutes in range(20, 0, -1)]
    assert not out["whole"] and out["said"].endswith(", nothing read from 12-09 00:00 to 12-24 15:23")


def test_without_a_channel_it_says_what_to_write_and_calls_nothing():
    slack = Slack()
    error = read(slack, settings={})["error"]
    assert 'channel = "C0123ABCD" under [part.slack]' in error and not slack.calls


@pytest.mark.parametrize("tool", ["slack_read_user_profile", "slack_read_channel", "slack_read_thread"])
def test_a_call_that_fails_is_an_error_in_one_line_never_an_empty_answer(tool):
    error = "execution_failed: channel_not_found\n\nDo not retry."
    out = read(Slack(post(900, link(SEVEN), who=ME), fail=lambda call: error if call["tool"] == tool else None))
    assert list(out) == ["error"] and "\n" not in out["error"]
    assert out["error"].startswith('Slack answered "execution_failed: channel_not_found". ') and "/mcp" in out["error"]


@pytest.mark.parametrize("text", ["<html>Bad gateway</html>", '{"surprise": 1}', "[]",
                                  '{"messages": "no channel here", "pagination_info": "", "result": ""}'])
@pytest.mark.parametrize("tool", ["slack_read_channel", "slack_read_thread"])
def test_an_answer_in_a_new_form_is_an_error_too(tool, text):
    class New(Slack):
        def answer(self, call):
            return {"text": text} if call["tool"] == tool else super().answer(call)
    out = read(New(post(900, link(SEVEN), who=ME)))
    assert list(out) == ["error"] and "can't read" in out["error"]


def test_a_profile_without_an_address_is_an_error_because_then_nobody_is_you():
    class Hidden(Slack):
        def slack_read_user_profile(self, response_format):
            return {"result": "octo.cat (octo)\nExample\nEngineer\nStatus:  \n"}
    assert "mail address" in read(Hidden(post(900, link(SEVEN), who=ME)))["error"]


def test_the_words_name_only_tools_that_exist_and_only_two_that_write():
    named = {tool for words in PART.glob("words/*.md") for tool in re.findall(r"slack_\w+", words.read_text())}
    assert named - set(TOML["read"]["calls"]["claude.ai Slack"]) == {"slack_add_reaction", "slack_send_message"}
