#!/usr/bin/env python3
"""Ratings of the recipes, read from the issues made with the rating form.

    python3 scripts/ratings.py fetch ratings.json    all of them, for build.py
    python3 scripts/ratings.py check                 the issue of this event

There is no database: the issues with the label "rating" are the ratings.

* The score counts at once. The newest of a person for a recipe replaces the
  older ones, so editing the issue, or sending a new one, changes the rating.
* The note is published only when a maintainer has added the label "note ok",
  and only as it was then: a note edited afterwards waits for the label again.
* An issue closed as "not planned" does not count: that is how a maintainer
  takes a rating out.

The issues are strangers' text. They are read as JSON, never through a shell,
and a rating that does not follow the form is left out.
"""

import json
import os
import re
import sys
import unicodedata
import urllib.request
from pathlib import Path

import recipelib
from recipelib import Refused

HEADINGS = ("Recipe", "Score", "Note", "Brewed")
STATEMENT = "I brewed this recipe, and this is my own opinion."
NO_ANSWER = "_No response_"
LABEL, NOTE_LABEL = "rating", "note ok"
NOTE_MAX = 500
MAX_BODY = 20_000
#: How many notes a recipe shows, newest first.
MAX_NOTES = 20
#: How many dates the index gives for a recipe: enough to see what is popular now.
MAX_DATES = 50
MAX_PAGES = 200

QUERY = """
query($owner: String!, $name: String!, $after: String) {
  repository(owner: $owner, name: $name) {
    issues(first: 100, after: $after, labels: ["rating"], orderBy: {field: CREATED_AT, direction: ASC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number body createdAt lastEditedAt stateReason
        author { __typename login }
        labels(first: 20) { nodes { name } }
        timelineItems(last: 50, itemTypes: [LABELED_EVENT]) {
          nodes { ... on LabeledEvent { createdAt label { name } } }
        }
      }
    }
  }
}
"""


# -- one rating ---------------------------------------------------------------


def sections(body: str) -> dict:
    """The answers of the form, by heading. Each must be there once, in order.

    A note may hold a line that looks like a heading. That is refused rather
    than guessed at.
    """
    lines = body.replace("\r\n", "\n").split("\n")
    starts = [(line[4:].strip(), n) for n, line in enumerate(lines) if line.startswith("### ")]
    if tuple(heading for heading, _ in starts) != HEADINGS:
        raise Refused("This is not a filled in rating form.")
    edges = [n for _, n in starts] + [len(lines)]
    return {
        heading: "\n".join(lines[edges[i] + 1: edges[i + 1]]).strip()
        for i, heading in enumerate(HEADINGS)
    }


def clean_note(text: str) -> str:
    """The note, or ``Refused`` with the rule it breaks."""
    if text == NO_ANSWER:
        return ""
    if len(text) > NOTE_MAX:
        raise Refused(f"The note is longer than {NOTE_MAX} characters.")
    if re.search(r"[<>]", text):
        raise Refused("The note must be plain text, without < or >.")
    if re.search(r"://|www\.|\]\(", text, re.IGNORECASE):
        raise Refused("The note must be without links.")
    if any(unicodedata.category(c) in ("Cc", "Cf", "Co", "Cs", "Cn") and c != "\n" for c in text):
        raise Refused("The note has hidden characters in it.")
    return re.sub(r"\n{3,}", "\n\n", text)


def read(body: str, slugs) -> dict:
    """``{"slug", "score", "note"}`` of an issue body, or ``Refused``."""
    if len(body) > MAX_BODY:
        raise Refused("The form is too long.")
    answers = sections(body)
    ticked = re.fullmatch(r"- \[[xX]\] (.+)", answers["Brewed"])
    if not ticked or " ".join(ticked.group(1).split()) != STATEMENT:
        raise Refused("The box under Brewed is not ticked.")
    if answers["Recipe"] not in slugs:
        raise Refused(
            "There is no recipe with that name. Use the last part of its address, "
            "such as backyard-pale-ale."
        )
    if not re.fullmatch(r"[1-5]", answers["Score"]):
        raise Refused("The score must be a whole number from 1 to 5.")
    return {
        "slug": answers["Recipe"],
        "score": int(answers["Score"]),
        "note": clean_note(answers["Note"]),
    }


# -- all of them --------------------------------------------------------------


def _note_approved(issue: dict) -> bool:
    """Whether a maintainer read the note as it is now."""
    if NOTE_LABEL not in {label["name"] for label in issue["labels"]["nodes"]}:
        return False
    given = [
        event["createdAt"] for event in issue["timelineItems"]["nodes"]
        if (event.get("label") or {}).get("name") == NOTE_LABEL
    ]
    # Both are UTC in the same form, so they compare as text.
    return bool(given) and (issue["lastEditedAt"] or "") < max(given)


def collect(issues, slugs) -> dict:
    """The ratings by slug: average, count, how many of each score, notes."""
    newest = {}
    for issue in issues:
        author = issue.get("author") or {}  # None: the account is deleted
        if author.get("__typename") != "User" or issue["stateReason"] == "NOT_PLANNED":
            continue
        try:
            rating = read(issue["body"] or "", slugs)
        except Refused:
            continue
        at = max(issue["createdAt"], issue["lastEditedAt"] or "")
        key = (rating["slug"], author["login"].casefold())
        if key in newest and (newest[key]["at"], newest[key]["number"]) > (at, issue["number"]):
            continue
        newest[key] = {
            **rating, "at": at, "sent": issue["createdAt"][:10], "number": issue["number"], "by": author["login"],
            "note": rating["note"] if _note_approved(issue) else "",
        }
    result = {}
    for slug in sorted({slug for slug, _ in newest}):
        mine = sorted(
            (r for (of, _), r in newest.items() if of == slug),
            key=lambda r: (r["at"], r["number"]), reverse=True,
        )
        scores = [r["score"] for r in mine]
        result[slug] = {
            "average": round(sum(scores) / len(scores), 2),
            "count": len(scores),
            "scores": [scores.count(n) for n in range(1, 6)],
            "newest": mine[0]["at"][:10],
            # When they were sent, not when they were changed: editing an old
            # rating does not make a recipe popular again.
            "dates": sorted((r["sent"] for r in mine), reverse=True)[:MAX_DATES],
            "notes": [
                {"by": r["by"], "score": r["score"], "date": r["at"][:10], "note": r["note"]}
                for r in mine if r["note"]
            ][:MAX_NOTES],
        }
    return result


def fetch(repository: str, token: str) -> list:
    """Every issue with the label, from GitHub. Any failure stops the build:
    a site without its ratings would look as if they had been taken away."""
    owner, name = repository.split("/")
    issues, after = [], None
    for _ in range(MAX_PAGES):
        request = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({
                "query": QUERY, "variables": {"owner": owner, "name": name, "after": after},
            }).encode(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=30) as answer:
            data = json.load(answer)
        if data.get("errors"):
            raise SystemExit("GitHub did not return the ratings.")
        page = data["data"]["repository"]["issues"]
        issues += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return issues
        after = page["pageInfo"]["endCursor"]
    raise SystemExit("There are more ratings than this script reads.")


def _slugs() -> set:
    return set(recipelib.read_all()[0])


def main(arguments) -> int:
    if arguments[:1] == ["fetch"] and len(arguments) == 2:
        found = collect(fetch(os.environ["GITHUB_REPOSITORY"], os.environ["GH_TOKEN"]), _slugs())
        Path(arguments[1]).write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
        print(f"{sum(r['count'] for r in found.values())} ratings of {len(found)} recipes.")
        return 0
    if arguments == ["check"]:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as file:
            body = json.load(file)["issue"].get("body") or ""
        try:
            rating = read(body, _slugs())
        except Refused as refused:
            answer = "This rating does not count yet:\n\n" + "".join(f"- {p}\n" for p in refused.problems)
            answer += "\nEdit the issue to fix it.\n"
            verdict = "refused"
        else:
            answer = (
                "Thank you. Your score is counted and shows on the site in a few minutes. "
                "HoppyBrew picks it up within about an hour. To change it, edit this issue.\n"
            )
            if rating["note"]:
                answer += "\nYour note is shown once somebody has read it.\n"
            verdict = "counted"
        Path(os.environ["RATING_ANSWER"]).write_text(answer, encoding="utf-8")
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
            file.write(f"verdict={verdict}\n")
        return 0
    raise SystemExit("Usage: ratings.py fetch <file> | ratings.py check")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
