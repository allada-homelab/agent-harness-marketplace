"""Who argues what in a dual review, and how each finding ends.

A row is one defect: the findings of either side that name it, or a blocker of the last review
that nobody named again. Rules only, no files: review.py reads the run folder and calls these."""

import re

RATINGS = ["none", "non-blocking", "blocking"]
CITATION = re.compile(r"[\w)\]]\.?\w*:\d+")


class Row:
    def __init__(self, findings, sides, alone):
        self.findings = findings
        self.ids = [f["id"] for f in findings]
        self.side = [*sides]  # who reported each finding; None for a carried one
        self.alone = alone  # one reviewer is left, so there is nobody to argue with
        # What each side rated it in round 1, and each side's latest word on it.
        self.raised = {side: self.lead(side)["severity"] for side in sides if side}
        self.carried = not self.raised
        self.last = dict(self.raised)
        self.answers = []  # (round, side, its verdict or None, whether it withdrew the finding)
        self.doubt = set()  # sides whose own blocker a stand-in gave up for them

    def lead(self, side=None):
        """The finding that speaks for the row, or for one side of it: the worst one."""
        return min(self.findings if side is None else self.own(side), key=lambda f: f["severity"] != "blocking")

    def own(self, side):
        return [f for f, by in zip(self.findings, self.side) if by == side]


def make_rows(findings, same, carried, alone):
    """Rows from {side: [finding]}, the groups of ids that are the same, and carried-over blockers."""
    by_id = {f["id"]: (f, side) for side, its in findings.items() for f in its}
    grouped = {i for group in same for i in group}
    return ([Row(*zip(*(by_id[i] for i in group)), alone) for group in same]
            + [Row([f], [side], alone) for i, (f, side) in by_id.items() if i not in grouped]
            + [Row([{"severity": "blocking", "action": "fix-before-merge", **f}], [None], alone) for f in carried])


def argued(row):
    """Only what someone would fix before the merge is argued."""
    return any(f["severity"] == "blocking" or f.get("action") == "fix-before-merge" for f in row.findings)


def hear(rows, number, side, answer, stand_in=False):
    """Takes in a side's answer to a round. A verdict that cites no code does not count. The reserve in a side's
    place cannot lower what that side raised: a blocker stays open until the side itself answers."""
    for row in rows:
        own = [f["id"] for f in row.own(side)]
        verdicts = [v for v in answer["verdicts"] if v["finding_id"] in row.ids and CITATION.search(v["evidence"])]
        verdict = verdicts[-1] if verdicts else None
        # Withdrawing one of two findings it made of one defect is not giving the defect up.
        withdrew = verdict["finding_id"] in answer["withdrawn"] if verdict else bool(own) and set(own) <= set(answer["withdrawn"])
        if not verdict and not withdrew:
            continue
        row.answers.append((number, side, verdict, withdrew))
        rating = "none" if withdrew or verdict["verdict"] == "REJECT" else verdict["severity"]
        raised = row.raised.get(side, "none")
        row.doubt.discard(side)
        if stand_in and RATINGS.index(rating) < RATINGS.index(raised):
            rating = raised
            if raised == "blocking":
                row.doubt.add(side)
        row.last[side] = rating


def disputed(row):
    return "blocking" in row.last.values() and (len(set(row.last.values())) > 1 or bool(row.doubt))


def docket(rows, number, sides):
    """{side: [(row, finding)]} for round 2, or for round 3 once round 2 was heard."""
    def asked(row, side):
        if number == 2:
            if side in row.raised:  # both raised it: the side that rated it lower answers first
                return row.raised[side] == "non-blocking" and "blocking" in row.raised.values()
            return argued(row)
        spoke = {s for _, s, _, _ in row.answers} - row.doubt
        if not disputed(row) or not spoke:
            return False
        waiting = [s for s in row.raised if s not in spoke]
        return side in waiting if waiting else row.last.get(side) == "blocking"

    def about(row, side):
        other = next((s for s in row.raised if s != side), None)
        return row.lead(other if number == 2 else side if side in row.raised else None)

    return {side: [(row, about(row, side)) for row in rows if asked(row, side)] for side in sides}


def ending(row):
    """(how the argument ended, severity) of a row."""
    ratings = set(row.last.values())
    if disputed(row):
        return "disputed", "blocking"
    if row.raised and all(row.last[side] == "none" for side in row.raised):
        return "withdrawn", "none"
    if len(row.last) < (1 if row.alone and row.carried else 2):
        return "unanswered" if argued(row) and not row.alone else "not cross-checked", row.lead()["severity"]
    if len(ratings) == 1:
        rating = ratings.pop()
        return "rejected" if rating == "none" else "both" if len(row.raised) > 1 else "confirmed", rating
    return "rejected by the other side", "non-blocking"


def allowed(row):
    """What the judge may make of a row. A blocker the two did not settle is the user's call, and
    so is a minor finding both call minor that the judge finds blocking. With one reviewer the judge's own read settles it."""
    how, severity = ending(row)
    open_ends = ["unresolved", "needs-check", "author-deferred"]
    if severity == "none":
        return ["withdrawn" if row.raised else "rejected", "not-worth-raising", "unresolved"]
    if severity == "blocking":
        return open_ends if how in ("disputed", "unanswered") else ["blocking", *open_ends, "dropped-by-judge"]
    words = ["non-blocking", "nit", "not-worth-raising", *open_ends, "dropped-by-judge"]
    if how == "rejected by the other side":
        words.append("rejected")
    return ["blocking", *words] if how in ("unanswered", "not cross-checked") else words
