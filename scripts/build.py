#!/usr/bin/env python3
"""Write the published site: index.json, the recipe files and a plain page.

    python3 scripts/build.py _site

What HoppyBrew reads is ``index.json`` (a summary of every recipe) and
``recipes/<slug>.json``. ``index.html`` is for people without HoppyBrew: no
scripts, no pictures, every text escaped.
"""

import json
import shutil
import sys
from html import escape
from pathlib import Path

import recipelib

SUMMARY_LENGTH = 280


def summary_of(text: str) -> str:
    """The description on one line, cut at a word."""
    line = " ".join(text.split())
    if len(line) <= SUMMARY_LENGTH:
        return line
    return line[: SUMMARY_LENGTH - 3].rsplit(" ", 1)[0].rstrip(",.;:") + "..."


def index_entry(recipe: dict) -> dict:
    figures, targets = recipe["calculated"], recipe.get("targets", {})
    names = [
        row["name"]
        for kind in ("fermentables", "hops", "miscs", "yeasts")
        for row in recipe.get(kind, [])
    ]
    entry = {
        "slug": recipe["slug"],
        "path": f"recipes/{recipe['slug']}.json",
        "name": recipe["name"],
        "beverage_type": recipe["beverage_type"],
        "style": recipe.get("style"),
        "author": recipe["author"],
        "licence": recipe["licence"],
        "summary": summary_of(recipe["description"]),
        "brewed": recipe["brewed"],
        "date_added": recipe["date_added"],
        "tags": recipe.get("tags", []),
        "ingredients": list(dict.fromkeys(names)),
        "batch_size_l": recipe["batch_size_l"],
        # The OG and FG a card shows: the author's target, else the estimate.
        "og": targets.get("og", figures["og"]),
        "fg": targets.get("fg", figures["fg"]),
        "abv_percent": figures["abv_percent"],
        "ibu": figures.get("ibu"),
        "colour_ebc": figures.get("colour_ebc"),
    }
    return {key: value for key, value in entry.items() if value is not None}


def build_index(recipes: dict) -> dict:
    return {
        "format_version": recipelib.FORMAT_VERSION,
        "updated": max((r["date_added"] for r in recipes.values()), default=None),
        "count": len(recipes),
        "recipes": [index_entry(recipes[slug]) for slug in sorted(recipes)],
    }


# -- the page -----------------------------------------------------------------

STYLE = """
body{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:46rem;padding:1.5rem;color:#1f2328;background:#fff}
article{border-top:1px solid #d0d7de;padding:1rem 0}
h2{margin:0;font-size:1.2rem}
p{margin:.4rem 0}
table{border-collapse:collapse;width:100%;font-size:.92rem}
td,th{text-align:left;padding:.15rem .5rem .15rem 0;vertical-align:top}
.muted{color:#57606a;font-size:.92rem}
.pre{white-space:pre-line}
@media (prefers-color-scheme:dark){body{color:#e6edf3;background:#0d1117}a{color:#58a6ff}
article{border-color:#30363d}.muted{color:#8b949e}}
"""


def _e(value) -> str:
    return escape(str(value), quote=True)


def _amount(row: dict) -> str:
    for key, unit in (
        ("amount_kg", "kg"), ("amount_l", "L"), ("amount_g", "g"), ("amount_ml", "ml"),
        ("amount_items", "pcs"), ("amount_packages", "pack"),
    ):
        if key in row:
            return f"{row[key]:g} {unit}"
    return ""


def _when(row: dict) -> str:
    parts = [row["use"]] if "use" in row else []
    if "time_min" in row:
        parts.append(f"{row['time_min']:g} min")
    if "days" in row:
        parts.append(f"{row['days']:g} days")
    return ", ".join(parts)


def _figures(recipe: dict) -> str:
    entry = index_entry(recipe)
    parts = [f"{entry['batch_size_l']:g} L", f"OG {entry['og']:.3f}", f"FG {entry['fg']:.3f}",
             f"{entry['abv_percent']:.1f} % ABV"]
    if "ibu" in entry:
        parts.append(f"{entry['ibu']:.0f} IBU")
    if "colour_ebc" in entry:
        parts.append(f"{entry['colour_ebc']:.0f} EBC")
    return " &middot; ".join(parts)


def _article(recipe: dict) -> str:
    rows = "".join(
        f"<tr><td>{_e(_amount(row))}</td><td>{_e(row['name'])}</td><td>{_e(_when(row))}</td></tr>"
        for kind in ("fermentables", "hops", "miscs", "yeasts")
        for row in recipe.get(kind, [])
    )
    mash = ""
    if "mash" in recipe:
        steps = "; ".join(
            f"{step['name']} {step['temperature_c']:g} C, {step['time_min']} min"
            for step in recipe["mash"]["steps"]
        )
        mash = f"<p>Mash: {_e(steps)}</p>"
    notes = f'<p class="pre">{_e(recipe["notes"])}</p>' if "notes" in recipe else ""
    style = recipe.get("style", {}).get("name")
    kind = recipe["beverage_type"].capitalize() + (f", {style}" if style else "")
    based = ""
    if "based_on" in recipe:
        origin = recipe["based_on"]
        based = f'<p class="muted">Based on {_e(origin["name"])} by {_e(origin["author"])}, {_e(origin["licence"])}.</p>'
    brewed = "" if recipe["brewed"] == "yes" else " &middot; Not brewed yet"
    slug = _e(recipe["slug"])
    return (
        f'<article id="{slug}"><h2>{_e(recipe["name"])}</h2>'
        f'<p class="muted">{_e(kind)}{brewed}</p><p>{_figures(recipe)}</p>'
        f'<p class="pre">{_e(recipe["description"])}</p>'
        f"<details><summary>The recipe</summary><table>{rows}</table>{mash}{notes}</details>{based}"
        f'<p class="muted">By {_e(recipe["author"])}, '
        '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. '
        f'<a href="recipes/{slug}.json">File</a></p></article>'
    )


def build_page(recipes: dict) -> str:
    ordered = sorted(recipes.values(), key=lambda r: r["name"].casefold())
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'\">"
        "<title>HoppyBrew recipes</title>"
        f"<style>{STYLE}</style></head><body><h1>HoppyBrew recipes</h1>"
        f"<p>{len(ordered)} beer and cider recipes, shared by the people who wrote them. Free to brew, "
        "change and pass on if you credit the author.</p>"
        "<p>In HoppyBrew, open Shared Recipes to browse them and copy one to your own recipes. "
        '<a href="https://github.com/hoppybrew/recipes">How to share yours</a>.</p>'
        + "".join(_article(recipe) for recipe in ordered)
        + "</body></html>\n"
    )


def build(target: Path) -> int:
    recipes, problems = recipelib.read_all()
    if problems:
        raise SystemExit("Not built: run scripts/validate.py to see what is wrong.")
    if target.exists():
        shutil.rmtree(target)
    (target / "recipes").mkdir(parents=True)
    (target / "schema").mkdir()
    for slug, recipe in recipes.items():
        # Written from what was checked, not copied from the file.
        (target / "recipes" / f"{slug}.json").write_text(recipelib.dump(recipe), encoding="utf-8")
    index = json.dumps(build_index(recipes), ensure_ascii=False, separators=(",", ":"))
    (target / "index.json").write_text(index + "\n", encoding="utf-8")
    (target / "index.html").write_text(build_page(recipes), encoding="utf-8")
    shutil.copyfile(recipelib.SCHEMA_FILE, target / "schema" / "recipe.schema.json")
    return len(recipes)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python3 scripts/build.py <folder>")
    print(f"{build(Path(sys.argv[1]))} recipes written.")
