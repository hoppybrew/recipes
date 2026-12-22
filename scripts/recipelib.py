"""Reading and checking recipe files. Python's standard library only.

Nothing is installed in the workflows of this repository, so that nothing but
the code you see here runs next to a token. That is why the schema is checked
by the small checker below: it knows exactly the JSON Schema keywords that
schema/recipe.schema.json uses, and stops at one it does not know.

Everything read here is somebody else's text. A message never repeats a value
from a recipe: it names the key and the rule.
"""

from __future__ import annotations

import json
import math
import os
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
RECIPES = ROOT / "recipes"
SCHEMA_FILE = ROOT / "schema" / "recipe.schema.json"

FORMAT_VERSION = 1
MAX_BYTES = 64 * 1024
MAX_DEPTH = 8
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SLUG_MAX = 60


class Refused(Exception):
    """The file is not one this repository takes; ``problems`` says why."""

    def __init__(self, *problems: str):
        super().__init__("; ".join(problems))
        self.problems = list(problems)


# -- reading ------------------------------------------------------------------


def _no_duplicates(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    found: Dict[str, Any] = {}
    for key, value in pairs:
        if key in found:
            raise Refused("A key is there twice in the same object.")
        found[key] = value
    return found


def _no_constant(_name: str) -> Any:
    raise Refused("NaN and Infinity are not numbers here.")


def _finite(text: str) -> float:
    number = float(text)
    if not math.isfinite(number):
        raise Refused("A number is too large.")
    return number


def _short_int(text: str) -> int:
    if len(text) > 15:
        raise Refused("A number is too large.")
    return int(text)


def _depth(value: Any, level: int = 1) -> int:
    if level > MAX_DEPTH:
        raise Refused("The file is nested too deeply.")
    if isinstance(value, dict):
        return max([level] + [_depth(v, level + 1) for v in value.values()])
    if isinstance(value, list):
        return max([level] + [_depth(v, level + 1) for v in value])
    return level


def parse(data: bytes) -> Dict[str, Any]:
    """The JSON object in ``data``, or :class:`Refused`."""
    if len(data) > MAX_BYTES:
        raise Refused(f"The recipe is larger than {MAX_BYTES // 1024} KB.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("The recipe is not UTF-8 text.") from None
    try:
        value = json.loads(
            text,
            object_pairs_hook=_no_duplicates,
            parse_constant=_no_constant,
            parse_float=_finite,
            parse_int=_short_int,
        )
    except RecursionError:
        raise Refused("The file is nested too deeply.") from None
    except ValueError as error:
        line = getattr(error, "lineno", None)
        where = f" (line {line})" if line else ""
        raise Refused(f"The recipe is not valid JSON{where}.") from None
    if not isinstance(value, dict):
        raise Refused("The recipe is not a JSON object.")
    _depth(value)
    return value


# -- the schema ---------------------------------------------------------------

_ANNOTATIONS = {"$schema", "$id", "title", "description"}
_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: not isinstance(v, bool)
    and (isinstance(v, int) or (isinstance(v, float) and v.is_integer())),
}


def _place(path: Tuple[Any, ...]) -> str:
    text = ""
    for part in path:
        if isinstance(part, int):
            text += f"[{part + 1}]"
        else:
            # A key the submitter invented is shown only as far as it is a word.
            word = part if re.fullmatch(r"[A-Za-z0-9_]{1,40}", part) else "(a key)"
            text += ("." if text else "") + word
    return text or "the recipe"


def check_schema(value: Any, schema: Dict[str, Any], path: Tuple[Any, ...] = ()) -> List[str]:
    """What is wrong with ``value`` under ``schema``, as sentences."""
    problems: List[str] = []
    here = _place(path)
    kind = schema.get("type")
    if kind is not None and not _TYPES[kind](value):
        return [f"{here} must be of type {kind}."]
    for keyword, rule in schema.items():
        if keyword in _ANNOTATIONS or keyword == "type":
            continue
        if keyword == "const":
            if value != rule or type(value) is not type(rule):
                problems.append(f"{here} must be {json.dumps(rule)}.")
        elif keyword == "enum":
            if value not in rule:
                problems.append(f"{here} must be one of: {', '.join(rule)}.")
        elif keyword == "minLength":
            if len(value) < rule:
                problems.append(f"{here} is empty or too short.")
        elif keyword == "maxLength":
            if len(value) > rule:
                problems.append(f"{here} is longer than {rule} characters.")
        elif keyword == "pattern":
            # fullmatch: "$" alone would let a trailing line break through.
            if not re.compile(rule).fullmatch(value):
                problems.append(
                    f"{here} holds characters that are not allowed there "
                    "(plain text only: no < or >, no control characters)."
                )
        elif keyword == "minimum":
            if value < rule:
                problems.append(f"{here} is below {rule}.")
        elif keyword == "maximum":
            if value > rule:
                problems.append(f"{here} is above {rule}.")
        elif keyword == "required":
            for key in rule:
                if key not in value:
                    problems.append(f"{_place(path + (key,))} is missing.")
        elif keyword == "minProperties":
            if len(value) < rule:
                problems.append(f"{here} is empty.")
        elif keyword == "additionalProperties":
            if rule is not False:
                raise ValueError("additionalProperties: only false is supported")
            for key in value:
                if key not in schema["properties"]:
                    problems.append(f"{_place(path + (key,))} is not a key of the format.")
        elif keyword == "properties":
            for key, sub in rule.items():
                if key in value:
                    problems.extend(check_schema(value[key], sub, path + (key,)))
        elif keyword == "minItems":
            if len(value) < rule:
                problems.append(f"{here} needs at least {rule}.")
        elif keyword == "maxItems":
            if len(value) > rule:
                problems.append(f"{here} has more than {rule}.")
                return problems
        elif keyword == "uniqueItems":
            if rule and len({json.dumps(v, sort_keys=True) for v in value}) != len(value):
                problems.append(f"{here} holds the same thing twice.")
        elif keyword == "items":
            for index, item in enumerate(value):
                problems.extend(check_schema(item, rule, path + (index,)))
        elif keyword == "oneOf":
            fitting = [sub for sub in rule if not check_schema(value, sub, path)]
            if len(fitting) != 1:
                names = " or ".join("/".join(sub.get("required", ["?"])) for sub in rule)
                problems.append(f"{here} needs exactly one of {names}.")
        elif keyword == "not":
            if not check_schema(value, rule, path):
                names = " and ".join(rule.get("required", ["?"]))
                problems.append(f"{here} cannot have both {names}.")
        else:
            raise ValueError(f"the schema uses {keyword!r}, which this checker does not know")
    return problems


def load_schema() -> Dict[str, Any]:
    return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))


# -- what the schema cannot say -----------------------------------------------

_BEER_ONLY = (
    "method", "boil_size_l", "boil_time_min", "efficiency_percent", "hops", "mash", "water",
)
_LINK = re.compile(r"://|\bwww\.|\b(?:javascript|vbscript)\s*:|\bdata\s*:\s*[a-z]+/", re.IGNORECASE)
#: Gravity points one kilogram of pure sugar gives in one litre.
_SUGAR_POINTS = 384.0


def _texts(value: Any, path: Tuple[Any, ...] = ()):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _texts(item, path + (key,))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _texts(item, path + (index,))
    elif isinstance(value, str):
        yield path, value


def _strongest_og_points(recipe: Dict[str, Any]) -> Optional[float]:
    """The gravity points if every bit of extract ended in the batch."""
    points = 0.0
    for row in recipe["fermentables"]:
        if "amount_l" in row:
            if "potential_sg" not in row:
                return None
            points += row["amount_l"] * (row["potential_sg"] - 1) * 1000
        elif "yield_percent" in row:
            points += row["amount_kg"] * row["yield_percent"] / 100 * _SUGAR_POINTS
        elif "potential_sg" in row:
            points += row["amount_kg"] * (row["potential_sg"] - 1) * 1000 * 8.3454
        elif not row.get("not_fermentable"):
            return None
    return points / recipe["batch_size_l"]


def check_sense(recipe: Dict[str, Any], today: Optional[date] = None) -> List[str]:
    """What a schema cannot check: do the parts fit each other?"""
    problems: List[str] = []
    cider = recipe["beverage_type"] == "cider"

    for path, text in _texts(recipe):
        if path != ("based_on", "url") and _LINK.search(text):
            problems.append(f"{_place(path)} holds a link. Recipes are plain text, without links.")
        if text != text.strip():
            problems.append(f"{_place(path)} starts or ends with a space.")
        if unicodedata.normalize("NFC", text) != text:
            problems.append(f"{_place(path)} is not in Unicode's usual form (NFC).")

    try:
        added = date.fromisoformat(recipe["date_added"])
        if added > (today or datetime.now(timezone.utc).date()) + timedelta(days=1):
            problems.append("date_added is in the future.")
    except ValueError:
        problems.append("date_added is not a date.")

    if cider:
        for key in _BEER_ONLY:
            if recipe.get(key):
                problems.append(f"{key} is for beer.")
        for key in ("ibu", "colour_ebc"):
            if key in recipe["calculated"]:
                problems.append(f"calculated.{key} is for beer.")
        if not any("amount_l" in row for row in recipe["fermentables"]):
            problems.append("A cider needs juice, in litres.")
    else:
        for index, row in enumerate(recipe["fermentables"]):
            if "amount_l" in row or row["type"] == "Juice":
                problems.append(f"fermentables[{index + 1}]: juice is for cider.")

    for index, hop in enumerate(recipe.get("hops", [])):
        dry = hop["use"] == "Dry Hop"
        if dry and "time_min" in hop:
            problems.append(f"hops[{index + 1}]: a dry hop has days, not time_min.")
        if not dry and "days" in hop:
            problems.append(f"hops[{index + 1}]: days is for a dry hop.")
    for index, yeast in enumerate(recipe["yeasts"]):
        low, high = yeast.get("min_temperature_c"), yeast.get("max_temperature_c")
        if low is not None and high is not None and low > high:
            problems.append(f"yeasts[{index + 1}]: the lowest temperature is above the highest.")

    # Plausible amounts.
    litres = recipe["batch_size_l"]
    if sum(row.get("amount_kg", 0) for row in recipe["fermentables"]) > litres * 1.0:
        problems.append("More than 1 kg of fermentables for each litre.")
    if sum(hop["amount_g"] for hop in recipe.get("hops", [])) > litres * 60:
        problems.append("More than 60 g of hops for each litre.")
    juice = sum(row.get("amount_l", 0) for row in recipe["fermentables"])
    if cider and not 0.5 * litres <= juice <= 1.5 * litres:
        problems.append("The juice does not fit the batch size.")

    # The figures against each other and against the ingredients.
    figures = recipe["calculated"]
    targets = recipe.get("targets", {})
    og, fg = targets.get("og", figures["og"]), targets.get("fg", figures["fg"])
    if fg > og:
        problems.append("The FG is above the OG.")
    elif abs((og - fg) * 131.25 - figures["abv_percent"]) > 0.2:
        problems.append("The ABV does not follow from the OG and the FG.")
    strongest = _strongest_og_points(recipe)
    if strongest is not None:
        share = (figures["og"] - 1) * 1000 / strongest if strongest > 0 else 99
        if not (0.85 if cider else 0.25) <= share <= 1.05:
            problems.append("The OG does not fit the ingredients and the batch size.")
    return problems


def check(recipe: Dict[str, Any], schema: Optional[Dict[str, Any]] = None,
          today: Optional[date] = None) -> List[str]:
    """Every problem of one recipe; an empty list when it is fine."""
    problems = check_schema(recipe, schema or load_schema())
    return problems or check_sense(recipe, today)


def slugify(name: str) -> str:
    """``"Häxan's Pale Ale!"`` -> ``"haxans-pale-ale"``. Always matches SLUG."""
    text = re.sub("['\u2019]", "", name)
    for letter, plain in (("ß", "ss"), ("ø", "o"), ("Ø", "o"), ("æ", "ae"), ("Æ", "ae"),
                          ("đ", "d"), ("ł", "l")):
        text = text.replace(letter, plain)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:SLUG_MAX].strip("-")
    if not slug:
        return "recipe"
    return slug if len(slug) >= 3 else f"{slug}-recipe"


def dump(recipe: Dict[str, Any]) -> str:
    """The file as this repository writes it."""
    return json.dumps(recipe, indent=2, ensure_ascii=False) + "\n"


def read_all(folder: Path = RECIPES) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[str]]]:
    """``(recipes by slug, problems by file name)`` of the whole folder."""
    schema = load_schema()
    recipes: Dict[str, Dict[str, Any]] = {}
    problems: Dict[str, List[str]] = {}
    names: Dict[str, str] = {}
    for entry in sorted(os.scandir(folder), key=lambda e: e.name):
        found: List[str] = []
        if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
            problems[entry.name] = ["Only recipe files belong in this folder."]
            continue
        slug = entry.name.removesuffix(".json")
        if slug == entry.name or len(slug) > SLUG_MAX or not SLUG.fullmatch(slug):
            problems[entry.name] = ["The file name must be the slug and .json."]
            continue
        with open(entry.path, "rb") as file:
            data = file.read(MAX_BYTES + 1)
        try:
            recipe = parse(data)
            found = check(recipe, schema)
        except Refused as refused:
            found = refused.problems
        if not found:
            if recipe["slug"] != slug:
                found.append("The slug is not the file name.")
            name = " ".join(recipe["name"].casefold().split())
            if name in names:
                found.append(f"{names[name]} has the same name.")
            names.setdefault(name, entry.name)
        if found:
            problems[entry.name] = found
        else:
            recipes[slug] = recipe
    return recipes, problems
