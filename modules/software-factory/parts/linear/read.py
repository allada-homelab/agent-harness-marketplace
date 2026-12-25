"""The reader of the part `linear`: the user's tickets, and what was said on those that wait for the user.

It lists the user's unfinished tickets that are started, or in the current or next cycle of their team; the unfinished
ones of the user or of nobody that carry one of the two labels below; and every ticket in `known`, whatever its state
and whoever's it is.

A comment on a listed ticket that carries the label ASKS is a signal, `words`, when it was written since the last read.
It stays one until the label is taken off: `keep` is {"read": <when>, "asks": [<the tickets with the label>], "told":
[<the ids of these comments>]}. When the label comes back, that is another question, which no older comment answers."""
import json
import sys
from datetime import datetime

SERVER = "claude.ai Linear"
ASKS, PICKED = "Factory: needs input", "Factory: approach picked"   # words/note.md says when they are set
OURS = "**Factory "    # how each comment starts that the factory writes on a ticket, from the user's account
REPO = "repo › "       # how Linear shows a label of the group "repo"; coding agents want each named owner/name
PAGE, BATCH = 50, 10   # the most tickets that ListIssues and RetrieveEntities give per call
OVERLAP = 600          # a comment written while the last read ran, on a ticket that asked then
STATES = {"triage": "open", "backlog": "open", "unstarted": "open", "started": "started",
          "completed": "done", "canceled": "dropped", "duplicate": "dropped"}
PRIORITIES = {"Urgent": 1, "High": 2, "Medium": 3, "Low": 4}
MINE = {"assignee": {"$is": "current"}}
WANTED = {"statusType": {"$not": ["completed", "canceled", "duplicate"]},
          "$or": [{**MINE, "statusType": {"$is": "started"}}, {**MINE, "cycle": {"$is": ["active", "next"]}},
                  {"assignee": {"$is": ["current", "missing"]}, "labels": {"$any": [ASKS, PICKED]}}]}


def fields(names, **deeper):
    """What to ask of a ticket, or of something on it."""
    return {**dict.fromkeys(names.split(), True), **{name: {"select": inner} for name, inner in deeper.items()}}


PERSON = fields("name role")
OTHER = fields("identifier statusType")
TICKET = {**fields("identifier title url status statusType priority dueDate assignee externalUserCreator labels",
                   creator=PERSON, cycle=fields("name endsAt isCurrent isNext"), pullRequests=fields("url"),
                   relations=fields("relationType", issue=OTHER)),
          "subIssues": {"limit": PAGE, "select": OTHER}}
COMMENT = fields("body createdAt url", author=PERSON)
TALK = fields("identifier", comments={**COMMENT, "replies": {"select": COMMENT}})


def labels(ticket):
    return [label["name"] for label in ticket["labels"]]


def calls(got, known):
    """Every call that the answers so far ask for, made or not."""
    pages = got["ListIssues"]
    out = [("GetCurrentUser", {"select": {"teams": True}})]
    out += [("ListIssues", {"view": {"type": "All"}, "limit": PAGE, "skip": PAGE * i,
                            "filter": WANTED, "select": TICKET})
            for i in range(1 + sum(page["page"]["hasMore"] for page in pages))]
    if pages and not pages[-1]["page"]["hasMore"]:
        listed = {t["identifier"]: labels(t) for page in pages for t in page["issues"]}
        asking = [key for key, names in listed.items() if ASKS in names]
        others = [key for key in dict.fromkeys(known) if key not in listed]
        out += [("RetrieveEntities", {"entities": [{"type": "Issue", "id": key} for key in keys[i:i + BATCH]],
                                      "selectByType": {"Issue": select}})
                for keys, select in ((asking, TALK), (others, TICKET)) for i in range(0, len(keys), BATCH)]
    return out


def who(person, me):
    """Trusted is who may write in the workspace: not a guest, an app, or somebody outside it, who has no role."""
    person = person or {}
    return {"name": person.get("name") or "someone", "trusted": person.get("role") in ("owner", "admin", "user"),
            "user": person.get("id") == me}


def group(ticket, team):
    cycle = ticket["cycle"]
    if not cycle:
        return None
    out = {"name": cycle["name"], "ends": cycle["endsAt"][:10]}
    when = "now" if cycle["isCurrent"] else "next" if cycle["isNext"] else None
    if when and ticket["identifier"].startswith(f"{team}-"):   # another team's cycle is no plan of the user's
        out["when"] = when
    return out


def item(t, me, team):
    names, kind = labels(t), t["statusType"]
    asks, picked = ASKS in names, PICKED in names
    first = [(r["issue"], {}) for r in t["relations"] if r["relationType"] == "blockedBy"]
    first += [(sub, {"sub": True}) for sub in t["subIssues"]["items"]]
    out = {
        "key": t["identifier"], "title": t["title"], "url": t["url"], "word": t["status"],
        # A kind of status that is new in Linear goes out as it is: the core leaves that ticket out, and says so.
        "state": "dropped" if t.get("trashed") else STATES.get(kind, kind),
        "by": who(t["creator"] or t["externalUserCreator"], me),
        "repo": next((name[len(REPO):] for name in names if name.lower().startswith(REPO)), None),
        "mine": t["assignee"]["id"] == me if t["assignee"] else None,
        "marks": [mark for mark, on in (("groomed", asks or picked), ("picked", picked), ("asks", asks)) if on],
        "needs": [{"key": other["identifier"], "state": STATES.get(other["statusType"], "unknown"), **sub}
                  for other, sub in first],
        "prs": [pr["url"] for pr in t["pullRequests"]],
        "priority": PRIORITIES.get(t["priority"]), "due": t["dueDate"], "group": group(t, team)}
    return {name: value for name, value in out.items() if value is not None}


def signals(talks, me, keep, now):
    out = []
    for t in talks:
        key = t["identifier"]
        since = keep.get("read", now) - (OVERLAP if key in keep.get("asks", [key]) else 0)
        for c in (c for top in t["comments"] for c in (top, *(top["replies"] or []))):
            at = datetime.fromisoformat(c["createdAt"]).timestamp()
            new = at > since or c["id"] in keep.get("told", [])
            by = who(c["author"], me)
            if new and not (by["user"] and c["body"].startswith(OURS)):
                out.append({"id": c["id"], "kind": "words", "key": key, "by": by,
                            "text": " ".join(c["body"].split())[:160], "url": c["url"], "at": int(at)})
    return out


def read(ask, team):
    got = {tool: [json.loads(a["text"]) for a in ask["answers"] if a["tool"] == tool]
           for tool in ("GetCurrentUser", "ListIssues", "RetrieveEntities")}
    made = [(a["tool"], a["args"]) for a in ask["answers"]]
    if left := [call for call in calls(got, ask["known"]) if call not in made]:
        return {"calls": [{"server": SERVER, "tool": tool, "args": args} for tool, args in left]}
    me = got["GetCurrentUser"][0]["user"]
    teams = [t["key"] for t in me["teams"]]
    if team not in teams:
        return {"error": f"you are in no Linear team {team}, only in {', '.join(teams) or 'none'}: "
                         "mend `team` under [part.linear] in your settings"}
    found = [t for answer in got["RetrieveEntities"] for t in answer["entities"]]   # without the keys Linear lacks
    talks = [t for t in found if "comments" in t]
    # By key: a ticket that moves in the list while its pages are read comes twice.
    tickets = {t["identifier"]: t for t in [*(t for page in got["ListIssues"] for t in page["issues"]),
                                            *(t for t in found if "comments" not in t)]}
    said = signals(talks, me["id"], ask["keep"], ask["now"])
    return {"items": [item(t, me["id"], team) for t in tickets.values()], "signals": said, "whole": True,
            "said": f"{len(tickets)} tickets",
            "keep": {"read": ask["now"], "asks": [t["identifier"] for t in talks], "told": [s["id"] for s in said]}}


def main(ask):
    team = ask["settings"].get("team")
    if not team:
        return {"error": 'say which Linear team is yours, by the letters its tickets start with: write team = "EX" '
                         "under [part.linear] in your settings"}
    for a in ask["answers"]:
        if "error" in a:
            return {"error": f"Linear answered \"{' '.join(a['error'].split())[:300]}\". If you are signed out, "
                             f"run /mcp and pick {SERVER}"}
    try:
        return read(ask, team)
    except (LookupError, TypeError, ValueError, AttributeError) as e:   # half a list would look like a quiet day
        return {"error": f"Linear's answer has a form that this version can't read ({e!r:.150}): update the plugin, "
                         "or report it"}


if __name__ == "__main__":
    print(json.dumps(main(json.load(sys.stdin))))
