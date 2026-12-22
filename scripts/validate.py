#!/usr/bin/env python3
"""Check every recipe in recipes/, or the files named on the command line.

    python3 scripts/validate.py
    python3 scripts/validate.py my-recipe.json

Exit code 0 when everything is fine, 1 when something is not.
"""

import sys
from pathlib import Path

import recipelib


def main(arguments) -> int:
    if arguments:
        problems = {}
        for name in arguments:
            path = Path(name)
            try:
                with open(path, "rb") as file:
                    recipe = recipelib.parse(file.read(recipelib.MAX_BYTES + 1))
                found = recipelib.check(recipe)
            except recipelib.Refused as refused:
                found = refused.problems
            except OSError:
                found = ["The file cannot be read."]
            if found:
                problems[ascii(path.name)] = found
        count = len(arguments)
    else:
        recipes, problems = recipelib.read_all()
        problems = {ascii(name): found for name, found in problems.items()}
        count = len(recipes) + len(problems)
        if not count:
            problems = {"recipes": ["There are no recipes."]}
    for name, found in problems.items():
        print(f"{name}:")
        for problem in found:
            print(f"  - {problem}")
    print(f"{count - len(problems)} of {count} recipes are fine.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
