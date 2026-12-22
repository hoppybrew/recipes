#!/usr/bin/env python3
"""Turn an accepted submission (an issue) into a recipe file.

Run by .github/workflows/accept.yml after a maintainer adds the label
"accepted". The issue is written by a stranger, so:

* its text is read from the event file GitHub writes (GITHUB_EVENT_PATH),
  never from the command line and never through a shell;
* it is parsed and checked as strictly as a file in a pull request;
* the file name, the slug and the date are made here, whatever it says;
* the messages name keys and rules and repeat nothing it says.

On success the file is written and its slug is put in GITHUB_OUTPUT. When it is
refused, nothing is written in recipes/, the reasons go to the file named by
ACCEPT_REPORT, and the exit code is 1.
"""

import json
import os
import re
import sys
from datetime import datetime, timezone

import recipelib
from recipelib import Refused

HEADINGS = ("Recipe", "Name to credit", "Licence")
STATEMENT = (
    "I wrote this recipe or may share it, and anyone may use it under CC BY 4.0 "
    "if they credit me."
)
NO_ANSWER = "_No response_"


def sections(body: str) -> dict:
    """The answers of the issue form, by heading. Each must be there once."""
    lines = body.replace("\r\n", "\n").split("\n")
    starts = {}
    for number, line in enumerate(lines):
        heading = line.strip().removeprefix("### ") if line.startswith("### ") else None
        if heading in HEADINGS:
            if heading in starts:
                raise Refused("The form has a heading twice. Please fill in a new form.")
            starts[heading] = number
    if list(starts) != list(HEADINGS):
        raise Refused("This is not a filled in recipe form. Please use the form.")
    edges = [starts[h] for h in HEADINGS] + [len(lines)]
    return {
        heading: "\n".join(lines[edges[i] + 1: edges[i + 1]]).strip()
        for i, heading in enumerate(HEADINGS)
    }


def recipe_text(answer: str) -> str:
    """The JSON in the answer, without the code fence around it."""
    fenced = re.fullmatch(r"(`{3,})(?:json)?[ \t]*\n(.*)\n\1", answer, re.DOTALL)
    text = (fenced.group(2) if fenced else answer).strip()
    # Pasted with its own fence inside the form's.
    inner = re.fullmatch(r"```(?:json)?[ \t]*\n(.*)\n```", text, re.DOTALL)
    return inner.group(1) if inner else text


def free_slug(name: str) -> str:
    base = recipelib.slugify(name)
    slug, number = base, 1
    while (recipelib.RECIPES / f"{slug}.json").exists():
        number += 1
        tail = f"-{number}"
        slug = base[: recipelib.SLUG_MAX - len(tail)].rstrip("-") + tail
    return slug


def accept(body: str) -> dict:
    """The recipe an issue body holds, checked and with our own slug and date."""
    if len(body.encode("utf-8", "replace")) > 2 * recipelib.MAX_BYTES:
        raise Refused("The issue is too long.")
    answers = sections(body)
    ticked = re.fullmatch(r"- \[[xX]\] (.+)", answers["Licence"])
    if not ticked or " ".join(ticked.group(1).split()) != STATEMENT:
        raise Refused("The licence box is not ticked.")
    recipe = recipelib.parse(recipe_text(answers["Recipe"]).encode("utf-8", "replace"))
    credit = answers["Name to credit"]
    if credit and credit != NO_ANSWER:
        recipe["author"] = credit
    if not isinstance(recipe.get("name"), str):
        raise Refused("name is missing.")
    recipe["slug"] = free_slug(recipe["name"])
    recipe["date_added"] = datetime.now(timezone.utc).date().isoformat()
    problems = recipelib.check(recipe)
    if problems:
        raise Refused(*problems[:20])
    existing, _ = recipelib.read_all()
    name = " ".join(recipe["name"].casefold().split())
    if any(" ".join(r["name"].casefold().split()) == name for r in existing.values()):
        raise Refused("There is a recipe with this name already. Please choose another name.")
    return recipe


def write(recipe: dict) -> str:
    slug = recipe["slug"]
    path = recipelib.RECIPES / f"{slug}.json"
    # Both hold by construction; checked again right before the write.
    if not recipelib.SLUG.fullmatch(slug) or path.parent != recipelib.RECIPES:
        raise Refused("No file name could be made from the name.")
    with open(path, "x", encoding="utf-8") as file:
        file.write(recipelib.dump(recipe))
    return slug


def main() -> int:
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as file:
        event = json.load(file)
    try:
        slug = write(accept(event["issue"].get("body") or ""))
    except Refused as refused:
        report = "This recipe cannot be added yet:\n\n" + "".join(
            f"- {problem}\n" for problem in refused.problems
        )
        report += (
            "\nEdit the issue to fix it. A maintainer can then accept it again.\n"
        )
        print(report)
        if os.environ.get("ACCEPT_REPORT"):
            with open(os.environ["ACCEPT_REPORT"], "w", encoding="utf-8") as file:
                file.write(report)
        return 1
    print(f"Written: recipes/{slug}.json")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
            file.write(f"slug={slug}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
