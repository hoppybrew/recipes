"""The scripts, with good and with hostile input. Standard library only.

    python3 -m unittest discover -s tests
"""

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.dont_write_bytecode = True

import accept  # noqa: E402
import build  # noqa: E402
import recipelib  # noqa: E402
from recipelib import Refused  # noqa: E402

BEER = json.loads((ROOT / "recipes" / "backyard-pale-ale.json").read_text(encoding="utf-8"))
CIDER = json.loads((ROOT / "recipes" / "orchard-gate-medium-cider.json").read_text(encoding="utf-8"))
SCHEMA = recipelib.load_schema()


def beer(**changes):
    return {**copy.deepcopy(BEER), **changes}


def problems(recipe):
    return recipelib.check(recipe, SCHEMA, today=date(2026, 12, 31))


def issue(recipe, credit="Test Brewer", tick="X", statement=accept.STATEMENT, fence=True):
    text = recipe if isinstance(recipe, str) else json.dumps(recipe, indent=2, ensure_ascii=False)
    if fence:
        text = f"```json\n{text}\n```"
    return f"### Recipe\n\n{text}\n\n### Name to credit\n\n{credit}\n\n### Licence\n\n- [{tick}] {statement}\n"


class TheFormat(unittest.TestCase):
    def test_every_recipe_here_is_fine(self):
        recipes, found = recipelib.read_all()
        self.assertEqual(found, {})
        self.assertGreaterEqual(len(recipes), 25)
        self.assertEqual({r["beverage_type"] for r in recipes.values()}, {"beer", "cider"})

    def test_a_file_is_written_the_way_it_is_kept(self):
        for path in (ROOT / "recipes").iterdir():
            text = path.read_text(encoding="utf-8")
            self.assertEqual(recipelib.dump(json.loads(text)), text, path.name)

    def test_every_object_of_the_schema_is_closed_and_every_text_is_bounded(self):
        def walk(node):
            if node.get("type") == "object":
                self.assertIs(node["additionalProperties"], False)
            if node.get("type") == "string" and "enum" not in node and "const" not in node:
                self.assertIn("pattern", node)
                self.assertTrue("maxLength" in node or "20[0-9]" in node["pattern"])
            if node.get("type") == "array":
                self.assertIn("maxItems", node)
            for value in node.get("properties", {}).values():
                walk(value)
            if "items" in node:
                walk(node["items"])
        walk(SCHEMA)

    def test_an_unknown_keyword_in_the_schema_stops_the_check(self):
        with self.assertRaises(ValueError):
            recipelib.check_schema({}, {"type": "object", "patternProperties": {}})

    def test_refused(self):
        hostile = {
            "html": beer(description="Nice <script>alert(1)</script>"),
            "html in an ingredient": beer(hops=[{**BEER["hops"][0], "name": "<img src=x onerror=alert(1)>"}]),
            "a script address": beer(notes="javascript:alert(1)"),
            "a data address": beer(notes="data:text/html;base64,PHNjcmlwdD4="),
            "a link": beer(description="See https://example.com/buy"),
            "a www link": beer(description="See www.example.com"),
            "a path in the slug": beer(slug="../../.github/workflows/evil"),
            "a slash in the slug": beer(slug="a/b"),
            "a dot in the slug": beer(slug="recipe.json"),
            "a line break after the slug": beer(slug="backyard-pale-ale\n"),
            "capitals in the slug": beer(slug="Backyard"),
            "shell signs in the slug": beer(slug="$(touch x)"),
            "another licence": beer(licence="All rights reserved"),
            "a non-commercial licence": beer(licence="CC-BY-NC-4.0"),
            "a licence in lower case": beer(licence="cc-by-4.0"),
            "an unknown key": beer(price=3),
            "an unknown key in a hop": beer(hops=[{**BEER["hops"][0], "supplier": "x"}]),
            "another version": beer(format_version=2),
            "true for a number": beer(batch_size_l=True),
            "text for a number": beer(batch_size_l="20"),
            "a negative amount": beer(batch_size_l=-20),
            "no yeast": beer(yeasts=[]),
            "no fermentables": beer(fermentables=[]),
            "a control character": beer(name="Bell\u0007"),
            "a line break in a name": beer(name="Two\nlines"),
            "text turned around": beer(name="Pale \u202eelA"),
            "an invisible character": beer(name="Pale\u200b Ale"),
            "a long name": beer(name="x" * 81),
            "a space at the end": beer(name="Pale Ale "),
            "a date that is none": beer(date_added="2026-02-31"),
            "a date in the future": beer(date_added="2031-01-01"),
            "juice in a beer": beer(fermentables=[{"name": "Apple", "type": "Juice", "amount_l": 20, "potential_sg": 1.05}]),
            "two amounts": beer(miscs=[{"name": "x", "type": "Other", "amount_g": 1, "amount_ml": 1}]),
            "no amount": beer(miscs=[{"name": "x", "type": "Other"}]),
            "minutes for a dry hop": beer(hops=[{"name": "x", "amount_g": 1, "use": "Dry Hop", "time_min": 5}]),
            "an ABV out of nowhere": beer(calculated={**BEER["calculated"], "abv_percent": 12}),
            "an OG out of nowhere": beer(calculated={"og": 1.12, "fg": 1.012, "abv_percent": 14.18}),
            "a kilogram of hops": beer(hops=[{"name": "x", "amount_g": 5000, "use": "Boil"}]),
            "a script in the source's address": beer(based_on={"name": "a", "author": "b", "licence": "CC-BY-4.0", "url": "javascript:alert(1)"}),
            "an insecure source address": beer(based_on={"name": "a", "author": "b", "licence": "CC-BY-4.0", "url": "http://example.com/"}),
            "a list for the recipe's name": beer(name=["x"]),
            "null": beer(style=None),
            "hops in a cider": {**copy.deepcopy(CIDER), "hops": BEER["hops"]},
            "a cider without juice": {**copy.deepcopy(CIDER), "fermentables": [{"name": "Sugar", "type": "Sugar", "amount_kg": 2, "yield_percent": 100}]},
        }
        for what, recipe in hostile.items():
            with self.subTest(what):
                self.assertTrue(problems(recipe))

    def test_allowed(self):
        for what, recipe in {
            "line breaks in the notes": beer(notes="One.\nTwo."),
            "letters of every language": beer(name="Čerstvé pivo · Übersee 黒"),
            "a colon after data": beer(notes="Fermentation data: see the table."),
            "a source": beer(based_on={"name": "a", "author": "b", "licence": "CC-BY-4.0", "url": "https://example.com/#a"}),
            "a cider stopped sweet": {**copy.deepcopy(CIDER), "targets": {"fg": 1.012},
                                      "calculated": {**CIDER["calculated"], "abv_percent": round((CIDER["calculated"]["og"] - 1.012) * 131.25, 2)}},
        }.items():
            with self.subTest(what):
                self.assertEqual(problems(recipe), [])

    def test_a_message_never_repeats_what_the_file_says(self):
        marker = "ZZMARKERZZ"
        for recipe in (
            beer(name=f"<{marker}>"), beer(licence=marker), beer(slug=marker), beer(**{f"{marker}<@someone>": 1}),
            beer(hops=[{**BEER["hops"][0], "use": marker}]), beer(date_added=marker),
        ):
            text = " ".join(problems(recipe))
            self.assertTrue(text)
            self.assertNotIn(marker + "<", text)
            self.assertNotIn("@", text)


class ReadingAFile(unittest.TestCase):
    def test_refused(self):
        for what, data in {
            "too large": b'{"a": "' + b"x" * (recipelib.MAX_BYTES + 1) + b'"}',
            "not JSON": b"rm -rf /",
            "a list": b"[]",
            "NaN": b'{"a": NaN}',
            "Infinity": b'{"a": -Infinity}',
            "a number that overflows": b'{"a": 1e999}',
            "a very long number": b'{"a": ' + b"9" * 5000 + b"}",
            "a key twice": b'{"licence": "CC-BY-4.0", "licence": "x"}',
            "nested deeply": b'{"a":' * 5000 + b"1" + b"}" * 5000,
            "nested a little too deeply": b'{"a":' * 12 + b"1" + b"}" * 12,
            "not UTF-8": b'{"a": "\xff"}',
        }.items():
            with self.subTest(what), self.assertRaises(Refused):
                recipelib.parse(data)

    def test_the_folder_takes_only_recipe_files(self):
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder)
            shutil.copy(ROOT / "recipes" / "backyard-pale-ale.json", place)
            (place / "sub").mkdir()
            (place / "notes.txt").write_text("x")
            (place / "UPPER.json").write_text("{}")
            (place / "other-name.json").write_text(recipelib.dump(BEER))
            os.symlink("/etc/passwd", place / "link.json")
            recipes, found = recipelib.read_all(place)
            self.assertEqual(set(recipes), {"backyard-pale-ale"})
            self.assertEqual(set(found), {"sub", "notes.txt", "UPPER.json", "other-name.json", "link.json"})
            self.assertEqual(len(found["other-name.json"]), 2)  # not its file name, and a second one


class Accepting(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        for name in ("recipes", "schema", "scripts"):
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__"))
        self.before = self.files()

    def files(self):
        return {str(p.relative_to(self.root)) for p in self.root.rglob("*")
                if p.is_file() and "run" not in p.parts}

    def run_accept(self, body, title="Recipe: x"):
        run = self.root / "run"
        run.mkdir(exist_ok=True)
        event, output, report = run / "event.json", run / "output", run / "report.md"
        output.write_text("")
        event.write_text(json.dumps({"issue": {"body": body, "title": title, "number": 7}}))
        done = subprocess.run(
            [sys.executable, "-B", str(self.root / "scripts" / "accept.py")],
            env={"GITHUB_EVENT_PATH": str(event), "GITHUB_OUTPUT": str(output),
                 "ACCEPT_REPORT": str(report), "PATH": os.environ["PATH"]},
            cwd=self.root, capture_output=True, text=True, timeout=60,
        )
        return done, output.read_text(), report.read_text() if report.exists() else ""

    def assert_refused(self, body):
        done, output, report = self.run_accept(body)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertEqual(output, "")
        self.assertIn("cannot be added yet", report)
        self.assertEqual(self.files(), self.before)
        return report

    def test_a_good_submission_becomes_a_file(self):
        recipe = beer(name="Häxan's Test Ale", slug="ignored", date_added="2020-01-01")
        done, output, _ = self.run_accept(issue(recipe, credit="A Brewer"))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(output, "slug=haxans-test-ale\n")
        self.assertEqual(self.files() - self.before, {"recipes/haxans-test-ale.json"})
        written = json.loads((self.root / "recipes" / "haxans-test-ale.json").read_text())
        self.assertEqual(written["author"], "A Brewer")
        self.assertNotEqual(written["date_added"], "2020-01-01")
        for key in ("fermentables", "hops", "yeasts", "calculated", "description"):
            self.assertEqual(written[key], recipe[key])

    def test_without_a_name_the_recipe_s_own_author_stays(self):
        done, _, _ = self.run_accept(issue(beer(name="Test Ale", author="Somebody"), credit="_No response_"))
        self.assertEqual(done.returncode, 0)
        self.assertEqual(json.loads((self.root / "recipes" / "test-ale.json").read_text())["author"], "Somebody")

    def test_windows_line_breaks_and_a_second_fence(self):
        text = "```json\n" + json.dumps(beer(name="Test Ale")) + "\n```"
        done, output, _ = self.run_accept(issue(text).replace("\n", "\r\n"))
        self.assertEqual((done.returncode, output), (0, "slug=test-ale\n"))

    def test_a_taken_name_is_refused_and_a_taken_slug_gets_a_number(self):
        self.assertIn("another name", self.assert_refused(issue(beer())))
        done, output, _ = self.run_accept(issue(beer(name="Backyard, Pale Ale")))
        self.assertEqual((done.returncode, output), (0, "slug=backyard-pale-ale-2\n"))

    def test_the_slug_is_ours_whatever_the_name(self):
        for name, slug in {
            "../../.github/workflows/evil": "github-workflows-evil",
            "$(touch pwned) `id`; rm -rf / && echo": "touch-pwned-id-rm-rf-echo",
            "\"; curl x | sh #": "curl-x-sh",
            "..": "recipe",
            "黒ビール": "recipe",
            "x\\..\\y": "x-y",
            "slug=evil": "slug-evil",
            "x" * 80: "x" * 60,
        }.items():
            with self.subTest(name):
                self.assertEqual(recipelib.slugify(name), slug)
                self.assertRegex(slug, r"\A[a-z0-9]+(-[a-z0-9]+)*\Z")

    def test_shell_signs_in_a_name_stay_text(self):
        done, output, _ = self.run_accept(issue(beer(name="$(touch pwned) `id`; true")))
        self.assertEqual((done.returncode, output), (0, "slug=touch-pwned-id-true\n"))
        self.assertEqual(self.files() - self.before, {"recipes/touch-pwned-id-true.json"})

    def test_refused_submissions_write_nothing(self):
        for what, body in {
            "nothing": "",
            "free text": "Please add my beer",
            "the box not ticked": issue(beer(name="T1"), tick=" "),
            "another statement": issue(beer(name="T1"), statement="I agree to nothing"),
            "another licence": issue(beer(name="T1", licence="CC-BY-NC-4.0")),
            "html": issue(beer(name="T1", description="<b>x</b>")),
            "a file that is too large": issue(beer(name="T1", notes="x" * 70000)),
            "an issue that is too long": "x" * 200000,
            "not JSON": issue("import os"),
            "a heading twice": issue(beer(name="T1")) + "\n### Recipe\n\n{}\n",
            "a heading inside the credit": issue(beer(name="T1"), credit="x\n### Licence\n\n- [X] y"),
            "html in the name to credit": issue(beer(name="T1"), credit="<a href=x>y</a>"),
            "two lines in the name to credit": issue(beer(name="T1"), credit="a\nb"),
            "a name to credit that is too long": issue(beer(name="T1"), credit="x" * 61),
            "an output trick": issue(beer(name="T1\nslug=evil")),
            "no name": issue({k: v for k, v in BEER.items() if k != "name"}),
            "a name that is a list": issue(beer(name=["T1"])),
        }.items():
            with self.subTest(what):
                self.assert_refused(body)

    def test_the_form_and_the_script_say_the_same(self):
        form = (ROOT / ".github" / "ISSUE_TEMPLATE" / "share-recipe.yml").read_text()
        self.assertIn(f"- label: {accept.STATEMENT}\n", form)
        self.assertEqual(tuple(re.findall(r"^      label: (.+)$", form, re.M)), accept.HEADINGS)
        self.assertEqual(re.findall(r"^    id: (.+)$", form, re.M), ["recipe", "credit", "licence"])


class TheSite(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.site = Path(self.folder.name) / "site"
        build.build(self.site)
        self.index = json.loads((self.site / "index.json").read_text(encoding="utf-8"))

    def test_the_index_names_every_file(self):
        recipes, _ = recipelib.read_all()
        self.assertEqual([r["slug"] for r in self.index["recipes"]], sorted(recipes))
        for entry in self.index["recipes"]:
            self.assertEqual(entry["path"], f"recipes/{entry['slug']}.json")
            self.assertEqual(json.loads((self.site / entry["path"]).read_text()), recipes[entry["slug"]])
            self.assertLessEqual(len(entry["summary"]), 280)

    def test_a_long_description_is_cut_at_a_word(self):
        text = build.summary_of("word " * 200)
        self.assertLessEqual(len(text), 280)
        self.assertTrue(text.endswith("word..."))

    def test_the_page_has_no_script_and_escapes_every_text(self):
        # Not possible through the checks; the page does not count on them.
        evil = beer(name="<script>x</script>", author='"><img src=x onerror=y>', description="<iframe>",
                    notes="</table><svg onload=z>")
        page = build.build_page({"evil": evil})
        tags = []
        parser = HTMLParser()
        parser.handle_starttag = lambda tag, attrs: tags.append((tag, dict(attrs)))
        parser.feed(page)
        names = {tag for tag, _ in tags}
        self.assertFalse(names & {"script", "img", "iframe", "svg"})
        self.assertFalse([a for _, attrs in tags for a in attrs if a.startswith("on")])
        self.assertIn("default-src 'none'", page)


class TheWorkflows(unittest.TestCase):
    files = {p.name: p.read_text() for p in (ROOT / ".github" / "workflows").glob("*.yml")}

    def test_actions_are_pinned_and_runners_are_github_s(self):
        for name, text in self.files.items():
            for used in re.findall(r"uses:\s*(\S+)", text):
                self.assertRegex(used, r"\Aactions/[a-z-]+@[0-9a-f]{40}\Z", name)
            for runner in re.findall(r"runs-on:\s*(.+)", text):
                self.assertEqual(runner.strip(), "ubuntu-24.04", name)
            self.assertIn("\npermissions: {}\n", text)

    def test_nobody_s_text_is_written_into_a_script(self):
        allowed = {
            "github.ref", "github.token", "github.event.issue.number", "github.event.sender.login",
            "runner.temp", "steps.read.outputs.slug", "steps.propose.outputs.branch",
            "needs.accept.outputs.branch", "steps.deployment.outputs.page_url",
        }
        for name, text in self.files.items():
            self.assertLessEqual(set(re.findall(r"\$\{\{\s*(.+?)\s*\}\}", text)), allowed, name)
            self.assertNotIn("pull_request_target", text)
            # An expression belongs in "env", "with", "group" or "url", never in "run".
            for block in re.findall(r"run: \|\n((?:          .*\n|\n)+)", text) + re.findall(r"run: ([^|\n]+)", text):
                self.assertNotIn("${{", block, name)


if __name__ == "__main__":
    unittest.main()
