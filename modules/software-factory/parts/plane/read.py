"""The reader of the part `plane`: the unfinished work items, in the projects that the settings name, that are assigned
to the user or to nobody, and every one in `known`, whatever its state and whoever's it is.

Nobody's text is trusted. Plane says which account wrote an item, but not whether a person or a program did, and an
agent with the user's token is the user there. So no item starts by itself, and none is called the user's own words.

Plane leaves out what an account may not see without a word about it, so a project where that can happen is an error.
What blocks an item from a project that the account is not in can't be told that way: Plane 1.5 hides it."""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import HTTPErrorProcessor, Request, build_opener

KEY = Path.home() / ".config/plane/read-key"   # one line, `X-API-Key: <the token>`, as curl takes it with -H @<file>
ASKS, PICKED = "Factory: needs input", "Factory: approach picked"   # words/note.md says when they are set
REPO = "repo:"   # how a label starts that names the repo of an item
STATES = {"backlog": "open", "unstarted": "open", "started": "started", "completed": "done", "cancelled": "dropped"}
PRIORITIES = {"urgent": 1, "high": 2, "medium": 3, "low": 4}
GUEST = 5
ITEM = {"expand": "state,labels,assignees,created_by",
        "fields": "id,project,sequence_id,name,parent,priority,target_date,state,labels,assignees,created_by"}


class Fail(Exception):
    """Something could not be read. The text is one line that says what to do; `status` is what Plane answered."""

    def __init__(self, text, status=None):
        super().__init__(text)
        self.status = status


class Plain(HTTPErrorProcessor):
    """Gives each answer as it came. So it follows no redirect: the next address would be given the token too."""

    def http_response(self, request, response):
        return response

    https_response = http_response


class Plane:
    def __init__(self, url, workspace):
        try:
            line = KEY.read_text().strip()
        except (OSError, ValueError):
            line = ""
        # Checked here, because Python shows a header that it can't send in its error.
        if not (found := re.fullmatch(r"X-API-Key: *([!-~]+)", line)):
            raise Fail(f"no token of Plane in {KEY}, or it is not one line `X-API-Key: <the token>`: the first lines "
                       "of this part's part.toml say how to make one")
        self.url, self.workspace, self.token = url, workspace, found[1]
        self.opener = build_opener(Plain)

    def get(self, path, **query):
        # Some gateways refuse the name that Python gives itself.
        call = Request(f"{self.url}/api/v1/workspaces/{quote(self.workspace, safe='')}/{path}?{urlencode(query)}",
                       headers={"X-API-Key": self.token, "User-Agent": "software-factory"})
        try:
            with self.opener.open(call, timeout=15) as answer:
                status, target, text = answer.status, answer.headers["Location"], answer.read().decode(errors="replace")
        except (OSError, HTTPException) as e:
            raise Fail(f"no answer from {self.url} ({getattr(e, 'reason', e)}): is this computer in the network where "
                       "Plane runs, and is `url` under [part.plane] right?") from None
        if status != 200:
            said = " ".join(text.replace(self.token, "…").split())[:200]
            raise Fail(self.advice(status, said, target), status)
        try:
            return json.loads(text)
        except ValueError:   # Plane answers an address that it does not know with its web app
            raise Fail(f"{self.url} answers with a web page: `url` under [part.plane] has to be the address of Plane "
                       "itself, with nothing behind the name") from None

    def advice(self, status, said, target):
        if target:
            other = re.match(r"(https?://)?[^/?]*", target)[0] or self.url
            return (f"{self.url} sends this call on to {other}: write that address as `url` under [part.plane], or let "
                    "calls to /api/ past the sign-in page that stands before Plane")
        if status == 401 or "token is not valid" in said:
            return f"Plane does not take the token in {KEY}: it is over or not whole, make a new one as part.toml says"
        if status == 403:
            return (f"the account of the token in {KEY} may not see the workspace {self.workspace}: add it there, or "
                    "mend `workspace` under [part.plane]")
        if status == 429:
            return ("Plane takes no more calls for now, and a read needs one for each open item: raise "
                    "API_KEY_RATE_LIMIT on its server, which is 60/minute at first")
        return f'Plane answered {status} "{said}": it is read again in a few minutes'

    def rows(self, path, **query):
        """All rows of a list, page by page, and how many there should be."""
        rows, more, cursor = [], True, "100:0:0"
        while more:
            page = self.get(path, per_page=100, cursor=cursor, **query)
            rows += page["results"]
            more, cursor = page["next_page_results"], page["next_cursor"]
        return rows, page["total_count"]


def projects(plane, wanted):
    """{id: identifier} of all projects, and the ids of those in the settings, once each can be read whole."""
    there = {one["identifier"]: one for one in plane.rows("projects/")[0]}
    for name in wanted:
        one = there.get(name)
        if not one or not one["is_member"]:
            mine = ", ".join(sorted(other for other, its in there.items() if its["is_member"]))
            raise Fail(f"the account of the token is in no project {name} of Plane, only in {mine or 'none'}: add it "
                       "there, or mend `projects` under [part.plane]")
        if one["archived_at"]:
            raise Fail(f"the project {name} is archived in Plane: take it out of `projects` under [part.plane]")
        if one["member_role"] == GUEST and not one["guest_view_all_features"]:
            raise Fail(f"Plane hides most items of {name} from the guest whose token this is: in that project, under "
                       'Settings > Members, switch on "Grant view access to all work items for guest users"')
    return {one["id"]: name for name, one in there.items()}, [there[name]["id"] for name in wanted]


def accounts(people, name):
    """The ids of the user's account. A wrong name would make each item of theirs look like somebody else's."""
    if not (found := {one["id"] for one in people if one["display_name"] == name}):
        raise Fail(f"nobody in these projects of Plane is called {name}: write your display name there as `me` under "
                   f"[part.plane], one of {', '.join(sorted({one['display_name'] for one in people}))}")
    return found


def read(settings, known):
    lacks = [name for name in ("url", "workspace", "me", "projects") if not settings.get(name)]
    if lacks or not isinstance(settings["projects"], dict) or not re.match(r"https?://", settings["url"]):
        return {"error": 'write under [part.plane] in your settings: url = "https://…", workspace = "home", '
                         'me = "<your display name>", projects = { EX = "octocat/hello" }'}
    plane = Plane(settings["url"].rstrip("/"), settings["workspace"])
    names, wanted = projects(plane, settings["projects"])

    def key(row):
        return f"{names[row['project']]}-{row['sequence_id']}"

    def state(row):
        if row["state"]["name"] in settings.get("landed", ()):
            return "landed"
        return STATES.get(row["state"]["group"], row["state"]["group"])

    def blocked_by(row):
        return plane.get(f"projects/{row['project']}/work-items/{row['id']}/relations/")["blocked_by"]

    def elsewhere(other):
        """What blocks an item and is not in a list, as a need."""
        try:
            row = plane.get(f"projects/{other[1]}/work-items/{other[0]}/", **ITEM)
        except Fail as e:
            if e.status == 404:   # archived, which only a finished one can be
                return None
            if e.status == 403:
                return {"key": "one that Plane does not show", "state": "unknown"}
            raise
        return {"key": key(row), "state": state(row)}

    with ThreadPoolExecutor(8) as pool:
        people = [one for its in pool.map(lambda id_: plane.get(f"projects/{id_}/members/"), wanted) for one in its]
        lists = list(pool.map(lambda id_: plane.rows(f"projects/{id_}/work-items/", **ITEM), wanted))
        me = accounts(people, settings["me"])
        rows = {row["id"]: row for its, _ in lists for row in its}
        listed = {}
        for id_, row in rows.items():
            assigned = {one["id"] for one in row["assignees"]}
            mine = bool(assigned & me) if assigned else None
            if key(row) in known or (mine is not False and state(row) not in ("done", "dropped")):
                listed[id_] = mine
        going = [rows[id_] for id_ in listed if state(rows[id_]) not in ("done", "dropped")]
        blockers = dict(zip((row["id"] for row in going), pool.map(blocked_by, going)))
        far = {one["issue_id"]: one["project_id"] for its in blockers.values() for one in its}
        far = {id_: project for id_, project in far.items() if id_ not in rows}
        first = {id_: {"key": key(row), "state": state(row)} for id_, row in rows.items()}
        first |= zip(far, pool.map(elsewhere, far.items()))

    subs = {}
    for id_, row in rows.items():
        subs.setdefault(row["parent"], []).append(id_)

    def item(id_, mine):
        row, before = rows[id_], [one["issue_id"] for one in blockers.get(id_, ())]
        labels = [label["name"] for label in row["labels"]]
        named = [label.removeprefix(REPO).strip() for label in labels if label.startswith(REPO)]
        marks = [mark for mark, label in (("asks", ASKS), ("picked", PICKED)) if label in labels]
        out = {"key": key(row), "title": row["name"], "url": f"{plane.url}/{plane.workspace}/browse/{key(row)}/",
               "state": state(row), "word": row["state"]["name"], "mine": mine,
               "by": {"name": (row["created_by"] or {}).get("display_name") or "somebody", "trusted": False},
               "repo": (named or [settings["projects"][names[row["project"]]]])[0] or None,
               "marks": ["groomed", *marks] if marks else [],
               "needs": [*(first[one] for one in before if first[one]),
                         *({**first[one], "sub": True} for one in subs.get(id_, ()) if one not in before)],
               "priority": PRIORITIES.get(row["priority"]), "due": row["target_date"]}
        return {name: value for name, value in out.items() if value is not None}

    items = [item(id_, mine) for id_, mine in listed.items()]
    said = [f"{len(going)} open"]
    if (gone := sum(total for _, total in lists) - len(rows)) > 0:   # one was taken away while the pages were read
        said.append(f"{gone} could not be read")
    return {"items": items, "whole": gone <= 0, "said": "; ".join(said)}


def main(ask):
    try:
        return read(ask["settings"], ask["known"])
    except Fail as e:
        return {"error": f"{e}"}
    except (LookupError, TypeError, ValueError, AttributeError) as e:   # half a list would look like a quiet day
        return {"error": f"Plane's answer has a form that this version can't read ({e!r:.150}): update the plugin, or "
                         "report it"}


if __name__ == "__main__":
    print(json.dumps(main(json.load(sys.stdin))))
