"""Checks the page (site/) without a browser: its parts fit together, and the JavaScript tests in tests/*.test.mjs pass.

Run: python3 -m unittest tests.test_page
"""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import og_image  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
APP = (SITE / "app.js").read_text(encoding="utf-8")
HTML = (SITE / "index.html").read_text(encoding="utf-8")
CSS = (SITE / "style.css").read_text(encoding="utf-8")
PAGES = [p for p in sorted(SITE.rglob("*.html")) if "vendor" not in p.parts]


def texts(language):
    """The names of all texts of one language in app.js (STR.sk or STR.en), without the page's own texts (STR.en.page)."""
    start = APP.index(f"\n    {language}: {{")
    block = APP[start:APP.index("\n    },\n", start)]
    block = re.sub(r"\n      page: \{.*?\n      \},", "", block, flags=re.S)
    block = re.sub(r'"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`', '""', block)  # text itself may contain "word:"
    block = re.sub(r"\{[^{}]*\}", "{}", re.sub(r"\([^()]*\) =>", "=>", block))
    return set(re.findall(r"[\n,{]\s*([A-Za-z]\w*):", block.split("{", 1)[1]))


class PageParts(unittest.TestCase):
    def test_both_languages_have_the_same_texts(self):
        self.assertGreater(len(texts("sk")), 60)
        self.assertEqual(texts("sk"), texts("en"))

    def test_every_text_the_code_uses_exists(self):
        used = set(re.findall(r"\bT\.(\w+)", APP))
        self.assertEqual(used - texts("sk") - {"page"}, set())  # T.page: the English page texts, Slovak ones are in index.html

    def test_every_element_the_code_looks_for_exists(self):
        made = HTML + APP  # the card and the list are written by app.js itself
        missing = {i for i in re.findall(r'\$\("#([\w-]+)"\)', APP) if f'id="{i}"' not in made}
        self.assertEqual(missing, set())

    def test_every_english_page_text_has_its_place(self):
        page = APP[APP.index("\n      page: {"):]
        page = page[:page.index("\n      },")]
        page = re.sub(r'"(?:[^"\\]|\\.)*"|`(?:[^`\\]|\\.)*`', '""', page)
        given = set(re.findall(r"[\n,{]\s*([A-Za-z]\w*):", page.split("{", 1)[1]))
        wanted = set(re.findall(r'data-t(?:-html|-aria|-ph)?="(\w+)"', HTML))
        self.assertEqual(wanted - given, set())

    def test_every_colour_is_defined_for_day_and_night(self):
        day, night = CSS.split("@media (prefers-color-scheme: dark)", 1)
        night = night[:night.index("\n}\n")]
        used = set(re.findall(r"var\((--[\w-]+)", CSS + APP + HTML)) | set(re.findall(r'css\("(--[\w-]+)"\)', APP))
        used = {u for u in used if not u.endswith("-")} - {"--c"}  # --c is set on each row, "--g-" is put together
        defined = set(re.findall(r"(--[\w-]+):", day))
        self.assertEqual(used - defined, set())
        colours = {name for name, value in re.findall(r"(--[\w-]+):\s*(#|rgb)", day)}
        self.assertEqual(colours - set(re.findall(r"(--[\w-]+):", night)), set())

    def test_every_file_the_pages_load_and_every_page_they_lead_to_exists(self):
        broken = set()
        for page in PAGES:
            links = re.findall(r'(?:src|href)="(?!https?:|#|mailto:|data:|tel:)([^"?#]+)', page.read_text(encoding="utf-8"))
            broken |= {f"{page.relative_to(SITE)}: {f}" for f in links if not (page.parent / f / ("index.html" if f.endswith("/") else "")).exists()}
        self.assertEqual(sorted(broken), [])

    def test_the_preview_picture_uses_the_colours_of_the_map(self):
        """scripts/og_image.py reads them from style.css; every kind of place on the map has one."""
        colour, group = og_image.colours()
        kinds = {f["properties"]["category"] for f in json.loads((SITE / "data/places.geojson").read_text(encoding="utf-8"))["features"]}
        self.assertEqual({kind for kind in kinds if not re.fullmatch(r"#\w{6}", colour.get(group.get(kind), ""))}, set())
        self.assertEqual(sorted(og_image.ORDER), sorted(colour))

    def test_no_copies_among_the_published_files(self):
        """iCloud calls its copies "index 2.html"; no file of ours has a space in its name."""
        self.assertEqual([p.relative_to(SITE).as_posix() for p in SITE.rglob("* *")], [])

    def test_all_pages_load_the_same_version_of_a_file(self):
        """After a change the number goes up; a page with the old one would keep the old look for returning visitors."""
        versions = {}
        for page in PAGES:
            for name, version in re.findall(r'"(?:\.\./)*([\w./-]+)\?v=(\d+)"', page.read_text(encoding="utf-8")):
                versions.setdefault(name, set()).add(version)
        self.assertIn("style.css", versions)
        self.assertEqual({name: v for name, v in versions.items() if len(v) > 1}, {})

    def test_links_from_other_pages_open_the_right_window(self):
        """okres/, produkt/ and pre-farmarov/ link to "../#sukromie"; the front page opens the notice."""
        asked = {name for page in PAGES for name in re.findall(r'href="(?:\.\./)+#(\w+)"', page.read_text(encoding="utf-8"))}
        self.assertIn("sukromie", asked)
        self.assertEqual({name for name in asked if f'"#{name}"' not in APP}, set())

    def test_the_javascript_tests_pass(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed; run `node --test tests/` where it is")
        run = subprocess.run([node, "--test", "tests/"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(run.returncode, 0, run.stdout[-3000:])


if __name__ == "__main__":
    unittest.main()
