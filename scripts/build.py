#!/usr/bin/env python3
"""Write the published site: index.json, the recipe files and a plain page.

    python3 scripts/build.py _site [ratings.json]

What HoppyBrew reads is ``index.json`` (a summary of every recipe),
``recipes/<slug>.json`` and, for a recipe that has been rated,
``ratings/<slug>.json``. The ratings come from ``scripts/ratings.py``; without
its file the site is built without them. ``index.html`` is for people without HoppyBrew: no
scripts, no pictures, every text escaped.
"""

import json
import re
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


def index_entry(recipe: dict, rating: dict | None = None) -> dict:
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
        "rating": rating and {key: rating[key] for key in ("average", "count", "newest", "dates")},
    }
    return {key: value for key, value in entry.items() if value is not None}


def build_index(recipes: dict, ratings: dict) -> dict:
    return {
        "format_version": recipelib.FORMAT_VERSION,
        "updated": max((r["date_added"] for r in recipes.values()), default=None),
        "count": len(recipes),
        "recipes": [index_entry(recipes[slug], ratings.get(slug)) for slug in sorted(recipes)],
    }


# -- the page -----------------------------------------------------------------

#: The groups of the page, in its order, and the words in a style's name that
#: put a recipe there. ``_MATCHING`` is the order they are tried in: a
#: "Coffee Stout" is a stout, an "Amber Lager" is a lager and not an amber ale.
FAMILIES = {
    "Pale ale, blonde and bitter": r"pale ale|bitter|blonde|golden|summer ale|cream ale|koelsch|kölsch|session beer",
    "IPA": r"india pale|\bipa\b|black ale|hoppy red",
    "Amber, brown and mild ale": r"red ale|amber|brown ale|mild|scottish|altbier|california common",
    "Porter and stout": r"porter|stout",
    "Pale lager": r"lager|pils|helles|festbier|dortmunder|kellerbier|leichtbier",
    "Amber and dark lager": r"(?:amber|dark|vienna).*lager|schwarzbier|dunkel|bock|maerzen|märzen|rotbier",
    "Wheat beer": r"wheat|weizen|witbier|weissbier",
    "Belgian and French ale": r"belgian|french|saison|dubbel|tripel|quadrupel|bière de garde",
    "Strong ale": r"barley ?wine|wheat ?wine|old ale|strong ale|scotch ale|wee heavy",
    "Smoked, rye and historical beer": r"smoke|rauch|grodziskie|rye|kentucky|sahti|gotland|kuit|historical",
    "Sour beer": r"sour|weisse\b|gose|lambic|gueuze|flanders|brett|wild",
    "Fruit, honey, coffee and spice": r"fruit|honey|coffee|chocolate|cocoa|pumpkin|spice|chili|field",
}
OTHER_BEER = "Other beer"
CIDER = "Cider and perry"
_MATCHING = (
    "IPA", "Porter and stout", "Smoked, rye and historical beer", "Sour beer",
    "Fruit, honey, coffee and spice", "Wheat beer", "Belgian and French ale", "Strong ale",
    "Amber and dark lager", "Pale lager", "Amber, brown and mild ale", "Pale ale, blonde and bitter",
)


def family_of(recipe: dict) -> str:
    """The group a recipe is shown in, from the name of its style."""
    if recipe["beverage_type"] == "cider":
        return CIDER
    style = recipe.get("style", {}).get("name", "").casefold()
    return next((name for name in _MATCHING if re.search(FAMILIES[name], style)), OTHER_BEER)

# The app's colours: a cool light blue in the light, a deep blue in the dark (docs/colours.md in
# hoppybrew/hoppybrew).
STYLE = """
:root{--bg:#ebf3fa;--text:#0e1a27;--muted:#435669;--line:#c3d5e6;--link:#845c00;color-scheme:light dark}
@media (prefers-color-scheme:dark){:root{--bg:#0a1420;--text:#f3f8fd;--muted:#a9bdd0;--line:#294660;--link:#ffc933}}
body{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:46rem;padding:1.5rem;color:var(--text);background:var(--bg)}
a{color:var(--link)}
a:hover{color:var(--text)}
article{border-top:1px solid var(--line);padding:1rem 0}
h2{margin:2.5rem 0 1rem;font-size:1.4rem}
h3{margin:0;font-size:1.2rem}
nav h2{margin:1.5rem 0 .5rem;font-size:1.2rem}
nav p{margin:.6rem 0}
p{margin:.4rem 0}
table{border-collapse:collapse;width:100%;font-size:.92rem}
td,th{text-align:left;padding:.15rem .5rem .15rem 0;vertical-align:top}
.muted{color:var(--muted);font-size:.92rem}
.pre{white-space:pre-line}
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


RATE_FORM = "https://github.com/hoppybrew/recipes/issues/new?template=rate-recipe.yml"


def _rated(rating: dict) -> str:
    brewers = "1 brewer" if rating["count"] == 1 else f"{rating['count']} brewers"
    return f"Rated {rating['average']:.1f} of 5 by {brewers}"


def _notes(rating: dict | None) -> str:
    if not rating or not rating["notes"]:
        return ""
    rows = "".join(
        f'<p class="pre">{_e(row["note"])}</p>'
        f'<p class="muted">{_e(row["by"])}, {_e(row["score"])} of 5, {_e(row["date"])}</p>'
        for row in rating["notes"]
    )
    return f"<details><summary>What brewers say</summary>{rows}</details>"


def _process(recipe: dict) -> str:
    """Mash, fermentation, carbonation and water: a line each, for what the recipe gives."""
    lines = []
    if "mash" in recipe:
        lines.append(("Mash", "; ".join(
            f"{step['name']} {step['temperature_c']:g} C, {step['time_min']} min"
            for step in recipe["mash"]["steps"]
        )))
    phases = []
    for phase in ("primary", "secondary", "conditioning"):
        row = recipe.get("fermentation", {}).get(phase)
        if row:
            at = f" at {row['temperature_c']:g} C" if "temperature_c" in row else ""
            phases.append(f"{phase} {row['days']} {'day' if row['days'] == 1 else 'days'}{at}")
    if phases:
        lines.append(("Fermentation", "; ".join(phases)))
    if "carbonation" in recipe:
        lines.append(("Carbonation", f"{recipe['carbonation']['co2_volumes']:g} volumes of CO2"))
    ions = [
        f"{ion} {recipe['water'][ion + '_ppm']:g}"
        for ion in ("calcium", "magnesium", "sodium", "chloride", "sulfate", "bicarbonate")
        if ion + "_ppm" in recipe.get("water", {})
    ]
    if ions:
        lines.append(("Water to aim for", ", ".join(ions) + " (ppm)"))
    return "".join(f"<p>{name}: {_e(text)}</p>" for name, text in lines)


def _article(recipe: dict, rating: dict | None = None) -> str:
    rows = "".join(
        f"<tr><td>{_e(_amount(row))}</td><td>{_e(row['name'])}</td><td>{_e(_when(row))}</td></tr>"
        for kind in ("fermentables", "hops", "miscs", "yeasts")
        for row in recipe.get(kind, [])
    )
    notes = f'<p class="pre">{_e(recipe["notes"])}</p>' if "notes" in recipe else ""
    style = recipe.get("style", {}).get("name")
    kind = recipe["beverage_type"].capitalize() + (f", {style}" if style else "")
    based = ""
    if "based_on" in recipe:
        origin = recipe["based_on"]
        based = f'<p class="muted">Based on {_e(origin["name"])} by {_e(origin["author"])}, {_e(origin["licence"])}.</p>'
    if rating:
        brewed = f" &middot; {_rated(rating)}"
    else:
        brewed = "" if recipe["brewed"] == "yes" else " &middot; Not brewed yet"
    slug = _e(recipe["slug"])
    return (
        f'<article id="{slug}"><h3>{_e(recipe["name"])}</h3>'
        f'<p class="muted">{_e(kind)}{brewed}</p><p>{_figures(recipe)}</p>'
        f'<p class="pre">{_e(recipe["description"])}</p>'
        f"<details><summary>The recipe</summary><table>{rows}</table>{_process(recipe)}{notes}</details>{_notes(rating)}{based}"
        f'<p class="muted">By {_e(recipe["author"])}, '
        '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. '
        f'<a href="recipes/{slug}.json">File</a> &middot; '
        f'<a href="{_e(RATE_FORM)}&amp;recipe={slug}">Rate it</a></p></article>'
    )


def _contents(groups: dict) -> str:
    """Every recipe's name as a link, by family."""
    lines = "".join(
        f'<p><a href="#{recipelib.slugify("family " + family)}"><strong>{_e(family)}</strong></a> '
        f'<span class="muted">({len(group)})</span><br>'
        + " &middot; ".join(f'<a href="#{_e(r["slug"])}">{_e(r["name"])}</a>' for r in group)
        + "</p>"
        for family, group in groups.items()
    )
    return f"<nav id=\"contents\"><h2>Contents</h2>{lines}</nav>"


def build_page(recipes: dict, ratings: dict | None = None) -> str:
    ratings = ratings or {}
    ordered = sorted(recipes.values(), key=lambda r: r["name"].casefold())
    groups = {
        family: group
        for family in (*FAMILIES, OTHER_BEER, CIDER)
        if (group := [r for r in ordered if family_of(r) == family])
    }
    sections = "".join(
        f'<section><h2 id="{recipelib.slugify("family " + family)}">{_e(family)}</h2>'
        + "".join(_article(recipe, ratings.get(recipe["slug"])) for recipe in group)
        + '<p><a href="#contents">Back to the contents</a></p></section>'
        for family, group in groups.items()
    )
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
        + _contents(groups)
        + sections
        + "</body></html>\n"
    )


def build(target: Path, ratings: dict | None = None) -> int:
    recipes, problems = recipelib.read_all()
    if problems:
        raise SystemExit("Not built: run scripts/validate.py to see what is wrong.")
    ratings = {slug: rating for slug, rating in (ratings or {}).items() if slug in recipes}
    if target.exists():
        shutil.rmtree(target)
    (target / "recipes").mkdir(parents=True)
    (target / "schema").mkdir()
    for slug, recipe in recipes.items():
        # Written from what was checked, not copied from the file.
        (target / "recipes" / f"{slug}.json").write_text(recipelib.dump(recipe), encoding="utf-8")
    if ratings:
        (target / "ratings").mkdir()
    for slug, rating in ratings.items():
        text = json.dumps({"slug": slug, **rating}, indent=2, ensure_ascii=False)
        (target / "ratings" / f"{slug}.json").write_text(text + "\n", encoding="utf-8")
    index = json.dumps(build_index(recipes, ratings), ensure_ascii=False, separators=(",", ":"))
    (target / "index.json").write_text(index + "\n", encoding="utf-8")
    (target / "index.html").write_text(build_page(recipes, ratings), encoding="utf-8")
    shutil.copyfile(recipelib.SCHEMA_FILE, target / "schema" / "recipe.schema.json")
    return len(recipes)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit("Usage: python3 scripts/build.py <folder> [ratings.json]")
    found = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")) if len(sys.argv) == 3 else {}
    print(f"{build(Path(sys.argv[1]), found)} recipes written.")
