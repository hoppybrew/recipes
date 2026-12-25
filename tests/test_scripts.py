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
import ratings  # noqa: E402
import recipelib  # noqa: E402
from recipelib import Refused  # noqa: E402

BEER = json.loads((ROOT / "recipes" / "backyard-pale-ale.json").read_text(encoding="utf-8"))
CIDER = json.loads((ROOT / "recipes" / "orchard-gate-medium-cider.json").read_text(encoding="utf-8"))
BASES = {recipe["slug"]: recipe for recipe in (BEER, CIDER)}
SAMPLES = json.loads((ROOT / "tests" / "samples.json").read_text(encoding="utf-8"))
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

    def test_the_samples(self):
        """tests/samples.json: a recipe, a change to it, and whether it is taken.

        HoppyBrew's own tests read a copy of the same file, so that the app and
        this repository agree about what a recipe is.
        """
        for sample in SAMPLES:
            with self.subTest(sample["what"]):
                recipe = {**copy.deepcopy(BASES[sample["base"]]), **sample["change"]}
                fits = not recipelib.check_schema(recipe, SCHEMA)
                self.assertEqual(fits, sample["fits_schema"])
                self.assertEqual(not problems(recipe), sample["accepted"])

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

    def test_the_page_says_how_to_ferment_carbonate_and_treat_the_water(self):
        page = build.build_page({"one": beer(
            fermentation={"primary": {"days": 1, "temperature_c": 18.5}, "conditioning": {"days": 21}},
            carbonation={"co2_volumes": 2.4},
            water={"calcium_ppm": 60, "sulfate_ppm": 0},
        )})
        self.assertIn("<p>Fermentation: primary 1 day at 18.5 C; conditioning 21 days</p>", page)
        self.assertIn("<p>Carbonation: 2.4 volumes of CO2</p>", page)
        self.assertIn("<p>Water to aim for: calcium 60, sulfate 0 (ppm)</p>", page)

    def test_the_page_leaves_out_what_a_recipe_does_not_say(self):
        bare = {k: v for k, v in beer().items() if k not in ("mash", "fermentation", "carbonation", "water")}
        page = build.build_page({"one": bare})
        for word in ("Mash:", "Fermentation:", "Carbonation:", "Water to aim for:"):
            self.assertNotIn(word, page)

    def test_every_recipe_is_on_the_page_once_and_every_link_in_it_leads_somewhere(self):
        page = (self.site / "index.html").read_text(encoding="utf-8")
        ids = re.findall(r' id="([^"]+)"', page)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(re.findall(r'<article id="([^"]+)"', page)),
                         {r["slug"] for r in self.index["recipes"]})
        self.assertLessEqual(set(re.findall(r'href="#([^"]+)"', page)), set(ids))

    def test_the_family_comes_from_the_style(self):
        for style, family in {
            "American-Style India Pale Lager": "IPA",
            "American-Style Stout": "Porter and stout",
            "American-Style Amber Lager": "Amber and dark lager",
            "German-Style Pilsener": "Pale lager",
            "Scottish-Style Export Ale": "Amber, brown and mild ale",
            "South German-Style Weizenbock": "Wheat beer",
            "Berliner-Style Weisse": "Sour beer",
            "Something New": build.OTHER_BEER,
        }.items():
            with self.subTest(style):
                self.assertEqual(build.family_of(beer(style={"name": style})), family)
        without = beer()
        without.pop("style", None)
        self.assertEqual(build.family_of(without), build.OTHER_BEER)


SLUGS = {"backyard-pale-ale", "orchard-gate-medium-cider"}


def form(recipe="backyard-pale-ale", score="4", note="_No response_", tick="X", statement=ratings.STATEMENT):
    return (f"### Recipe\n\n{recipe}\n\n### Score\n\n{score}\n\n### Note\n\n{note}\n\n"
            f"### Brewed\n\n- [{tick}] {statement}\n")


def rated(number, by="ann", created="2026-12-20T10:00:00Z", edited=None, approved=None,
          labelled=True, reason=None, kind="User", **answers):
    """An issue as GitHub returns it. ``approved``: when "note ok" was added."""
    names = ["rating"] + (["note ok"] if approved and labelled else [])
    return {
        "number": number, "body": form(**answers), "createdAt": created, "lastEditedAt": edited,
        "stateReason": reason, "author": by and {"__typename": kind, "login": by},
        "labels": {"nodes": [{"name": name} for name in names]},
        "timelineItems": {"nodes": [{"createdAt": created, "label": {"name": "rating"}}] + (
            [{"createdAt": approved, "label": {"name": "note ok"}}] if approved else [])},
    }


class Ratings(unittest.TestCase):
    def of(self, *issues):
        return ratings.collect(issues, SLUGS).get("backyard-pale-ale")

    def test_the_average_and_how_many_of_each(self):
        found = self.of(rated(1, "ann", score="5"), rated(2, "bob", score="4"), rated(3, "cat", score="4"))
        self.assertEqual((found["average"], found["count"], found["scores"]), (4.33, 3, [0, 0, 0, 2, 1]))
        self.assertEqual(found["newest"], "2026-12-20")

    def test_one_for_each_person_and_the_newest_counts(self):
        first = rated(1, "Ann", score="1")
        later = rated(2, "ann", created="2026-12-21T10:00:00Z", score="5")
        self.assertEqual(self.of(later, first)["scores"], [0, 0, 0, 0, 1])
        # The first one changed after the second was sent.
        again = rated(1, "Ann", edited="2026-12-22T10:00:00Z", score="2")
        self.assertEqual(self.of(again, later)["scores"], [0, 1, 0, 0, 0])

    def test_the_dates_are_when_they_were_sent(self):
        found = self.of(
            rated(1, "ann", created="2026-10-01T10:00:00Z", edited="2026-12-22T10:00:00Z"),
            rated(2, "bob", created="2026-12-05T10:00:00Z"),
        )
        self.assertEqual((found["dates"], found["newest"]), (["2026-12-05", "2026-10-01"], "2026-12-22"))
        many = self.of(*(rated(n, f"brewer{n}") for n in range(60)))
        self.assertEqual((many["count"], len(many["dates"])), (60, ratings.MAX_DATES))

    def test_what_does_not_count(self):
        for what, one in {
            "taken out": rated(1, reason="NOT_PLANNED"),
            "a bot": rated(1, kind="Bot"),
            "a deleted account": rated(1, by=None),
            "no such recipe": rated(1, recipe="../../etc/passwd"),
            "a half": rated(1, score="4.5"),
            "six": rated(1, score="6"),
            "two digits": rated(1, score="55"),
            "another numeral": rated(1, score="\u0664"),
            "not brewed": rated(1, tick=" "),
            "another statement": rated(1, statement="Nice"),
            "a heading in the note": rated(1, note="x\n### Score\n\n5"),
            "a link": rated(1, note="see https://example.org"),
            "html": rated(1, note="<img src=x>"),
            "a hidden character": rated(1, note="a\u202eb"),
            "a long note": rated(1, note="x" * 501),
            "no form": {**rated(1), "body": "five stars"},
            "no text": {**rated(1), "body": None},
        }.items():
            with self.subTest(what):
                self.assertIsNone(self.of(one))
        self.assertIsNotNone(self.of(rated(1, reason="COMPLETED")))

    def test_a_note_is_shown_only_as_it_was_approved(self):
        for what, one, shown in (
            ("never read", rated(1, note="Good"), False),
            ("read", rated(1, note="Good", approved="2026-12-20T12:00:00Z"), True),
            ("label taken off", rated(1, note="Good", approved="2026-12-20T12:00:00Z", labelled=False), False),
            ("changed since", rated(1, note="Bad", approved="2026-12-20T12:00:00Z", edited="2026-12-20T12:00:01Z"), False),
            ("changed in the same second", rated(1, note="Bad", approved="2026-12-20T12:00:00Z",
                                                 edited="2026-12-20T12:00:00Z"), False),
            ("changed, and read again", rated(1, note="Good", approved="2026-12-20T13:00:00Z",
                                              edited="2026-12-20T12:00:01Z"), True),
        ):
            with self.subTest(what):
                found = self.of(one)
                self.assertEqual(found["count"], 1)
                self.assertEqual([n["note"] for n in found["notes"]], ["Good"] if shown else [])

    def test_the_form_and_the_script_say_the_same(self):
        text = (ROOT / ".github" / "ISSUE_TEMPLATE" / "rate-recipe.yml").read_text()
        self.assertIn(f"- label: {ratings.STATEMENT}\n", text)
        self.assertEqual(tuple(re.findall(r"^      label: (.+)$", text, re.M)), ratings.HEADINGS)
        # HoppyBrew fills in the form by these.
        self.assertEqual(re.findall(r"^    id: (.+)$", text, re.M), ["recipe", "score", "note", "brewed"])

    def test_the_answer_repeats_nothing_of_the_issue(self):
        for body, verdict in ((form(note="ZZMARKERZZ"), "counted"), (form(recipe="ZZMARKERZZ"), "refused")):
            with self.subTest(verdict), tempfile.TemporaryDirectory() as folder:
                run = Path(folder)
                (run / "event").write_text(json.dumps({"issue": {"body": body}}))
                done = subprocess.run(
                    [sys.executable, "-B", str(ROOT / "scripts" / "ratings.py"), "check"],
                    env={"GITHUB_EVENT_PATH": str(run / "event"), "GITHUB_OUTPUT": str(run / "out"),
                         "RATING_ANSWER": str(run / "answer")},
                    capture_output=True, text=True, timeout=60,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual((run / "out").read_text(), f"verdict={verdict}\n")
                self.assertNotIn("ZZMARKERZZ", (run / "answer").read_text() + done.stdout)

    def test_the_site_with_ratings(self):
        found = ratings.collect([
            rated(1, "ann", score="5", note='Bright & "dry"', approved="2026-12-20T12:00:00Z"),
            rated(2, "bob", score="4", note="Unread"),
        ], SLUGS)
        with tempfile.TemporaryDirectory() as folder:
            site = Path(folder) / "site"
            build.build(site, {**found, "gone": found["backyard-pale-ale"]})
            index = {r["slug"]: r for r in json.loads((site / "index.json").read_text())["recipes"]}
            self.assertEqual(index["backyard-pale-ale"]["rating"],
                             {"average": 4.5, "count": 2, "newest": "2026-12-20",
                              "dates": ["2026-12-20", "2026-12-20"]})
            self.assertNotIn("rating", index["orchard-gate-medium-cider"])
            self.assertEqual([p.name for p in (site / "ratings").iterdir()], ["backyard-pale-ale.json"])
            page = (site / "index.html").read_text()
            self.assertIn("Rated 4.5 of 5 by 2 brewers", page)
            self.assertIn("Bright &amp; &quot;dry&quot;", page)
            self.assertNotIn("Unread", page)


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
            "github.event.issue.state", "steps.read.outputs.verdict",
            # The group of publish.yml: compares labels, and comes out as "pages" or a number.
            "(github.event_name != 'issues' || contains(github.event.issue.labels.*.name, 'rating') || "
            "github.event.label.name == 'rating') && 'pages' || github.run_id",
        }
        for name, text in self.files.items():
            self.assertLessEqual(set(re.findall(r"\$\{\{\s*(.+?)\s*\}\}", text)), allowed, name)
            self.assertNotIn("pull_request_target", text)
            # An expression belongs in "env", "with", "group" or "url", never in "run".
            for block in re.findall(r"run: \|\n((?:          .*\n|\n)+)", text) + re.findall(r"run: ([^|\n]+)", text):
                self.assertNotIn("${{", block, name)


if __name__ == "__main__":
    unittest.main()
