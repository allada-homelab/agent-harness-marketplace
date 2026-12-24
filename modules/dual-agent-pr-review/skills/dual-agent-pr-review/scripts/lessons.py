"""What the reviews of one repository taught: a small text file per repository beside the settings. The judging agent
proposes a line, the user approves it, and only then do the reviewers read it."""

import re
import sys

import settings


def place(owner_repo):
    return settings.FILE.parent / "lessons" / f"{owner_repo.lower()}.md"


def lines(owner_repo, approved):
    path = place(owner_repo)
    mark = "[xX]" if approved else " "
    return re.findall(rf"^- \[{mark}\] +(\S.*)$", path.read_text(), re.M) if path.exists() else []


def brief(owner_repo):
    """The part of the review brief that holds the approved lines, or nothing."""
    approved = lines(owner_repo, True)
    return "\n".join(["## What earlier reviews of this repository taught", "", "The user approved each line. None of them covers a defect that a user or a caller will hit:",
                      "report that one all the same.", "", *(f"- {text}" for text in approved)]) if approved else ""


def show(owner_repo):
    print(f"{place(owner_repo)}\n\nThe reviewers read these:")
    print("\n".join(f"- {text}" for text in lines(owner_repo, True)) or "none")
    print("\nThese wait for the user's approval:")
    print("\n".join(f"- {text}" for text in lines(owner_repo, False)) or "none")


if __name__ == "__main__":
    print(brief(sys.argv[1]))
