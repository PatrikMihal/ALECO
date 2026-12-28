"""Checks scripts/build_pages.py: the pages for districts and products say the right things in correct Slovak.

Run: python3 -m unittest discover tests
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_pages as bp  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SQUARE = [[18.0, 48.0], [18.4, 48.0], [18.4, 48.3], [18.0, 48.3], [18.0, 48.0]]


def place(i, category="farm", okres="Levice", **more):
    """A made-up place."""
    return {"id": f"osm-n{i}", "name": f"Farma {i}", "category": category, "okres": okres, "obec": "Šahy", "kraj": "Nitriansky", "kraj_id": "nr",
            "bio": False, "source": "osm", "lon": 18.0 + i / 100, "lat": 48.1, **more}


class WordsTest(unittest.TestCase):
    """Slovak numbers and lists."""

    def test_numbers(self):
        """1 farma, 2 to 4 farmy, 5 and more fariem; 0 like many."""
        self.assertEqual([bp.count(n, "farm") for n in (1, 2, 4, 5, 22, 0)], ["1 farma", "2 farmy", "4 farmy", "5 fariem", "22 fariem", "0 fariem"])

    def test_a_list_ends_with_and(self):
        """Commas, then "a"."""
        self.assertEqual([bp.listed(x) for x in (["a"], ["a", "b"], ["a", "b", "c"])], ["a", "a a b", "a, b a c"])

    def test_only_one_and_in_a_list(self):
        """Not "3 trhy a 1 farma a ďalšie"."""
        many = [place(i, kind) for i, kind in enumerate(["farm", "farm", "market", "bakery", "winery"])]
        self.assertEqual(bp.most(many[:3]), "2 farmy a 1 trh")
        self.assertEqual(bp.most(many), "2 farmy, 1 trh, 1 pekáreň a ďalšie")

    def test_no_lonely_letters_at_the_end_of_a_line(self):
        """Slovak keeps "v okrese" and "8 pekární" together."""
        self.assertEqual(bp.tie("Jedlo v okrese Ilava, 8 pekární a 3 trhy, 1\u00a0362 miest"), "Jedlo v\u00a0okrese Ilava, 8\u00a0pekární a\u00a03\u00a0trhy, 1\u00a0362\u00a0miest")

    def test_names_on_the_small_map_leave_the_dots_visible(self):
        """A name moves below or beside its village when dots are above it, and two names never overlap."""
        dots = [(100, 80), (104, 82), (96, 81)]
        [(name, x, y)] = bp.labels([("Obec", 100, 95)], dots, 640)
        half = 4.4 * len(name)
        self.assertFalse(any(x - half < dx < x + half and y - 15 < dy < y + 5 for dx, dy in dots), (x, y))
        both = bp.labels([("Prvá", 300, 200), ("Druhá", 303, 201)], [], 640)
        self.assertTrue(abs(both[0][1] - both[1][1]) > 30 or abs(both[0][2] - both[1][2]) >= 20, both)

    def test_big_numbers(self):
        """With a space that does not break the line."""
        self.assertEqual([bp.number(n) for n in (38, 1362)], ["38", "1\u00a0362"])

    def test_every_type_of_place_has_its_words(self):
        """And belongs to exactly one group of the map's legend."""
        for kind in bp.KINDS:
            self.assertEqual(sum(kind in kinds for _, _, kinds in bp.GROUPS), 1, kind)

    def test_the_big_cities_are_one_page(self):
        """Nobody looks for bread in "okres Bratislava III"; the land around Košice is a district of its own."""
        self.assertEqual([bp.area(place(1, okres=o)) for o in ("Bratislava III", "Košice IV", "Košice-okolie", "Levice")],
                         ["Bratislava", "Košice", "Košice-okolie", "Levice"])

    def test_where(self):
        """In, with the right ending."""
        self.assertEqual([bp.inside(a) for a in ("Bratislava", "Košice", "Levice")], ["v Bratislave", "v Košiciach", "v okrese Levice"])

    def test_addresses_have_no_accents(self):
        """They are typed and shared."""
        self.assertEqual([bp.slug(a) for a in ("Nové Mesto nad Váhom", "Košice-okolie", "Čadca")], ["nove-mesto-nad-vahom", "kosice-okolie", "cadca"])

    def test_opening_hours_read_like_on_the_map(self):
        """The same short days as on the place's card."""
        self.assertEqual(bp.hours("Mo-Fr 08:00-17:00; Sa off; PH off"), "Po–Pi 08:00–17:00; So zatvorené; sviatky zatvorené")
        self.assertEqual(bp.hours("Apr-Oct: Mo,We 09:00-12:00; 24/7"), "apr.–okt.: Po, St 09:00–12:00; nonstop")

    def test_long_product_lists_are_cut_at_a_comma(self):
        """The whole list is on the card."""
        text = bp.short("med agátový, med lipový, med lesný, propolis, peľ", 30)
        self.assertEqual(text, "med agátový, med lipový…")
        self.assertEqual(bp.short("med, peľ", 30), "med, peľ")
        self.assertEqual(bp.short("Arónia, 100 % šťava; Cvikla, 100 % šťava; Jablko, 100 % šťava", 50), "Arónia, 100 % šťava; Cvikla, 100 % šťava…")


class RowTest(unittest.TestCase):
    """One place in a list."""

    def test_it_leads_to_the_place_on_the_map(self):
        """With its type and village."""
        row = bp.row(place(5, name="Farma <Uhliar> & syn"), "../../")
        self.assertIn('href="../../?miesto=osm-n5"', row)
        self.assertIn("Farma &lt;Uhliar&gt; &amp; syn", row)
        self.assertIn("Šahy", row)

    def test_the_house_number_of_a_village_without_streets(self):
        """"Dedina 57" says where to knock; "Dedina" alone does not, and "57, Dedina" is no address."""
        row = bp.row(place(5, address="Dedina 57", obec="Dedina", okres="Zvolen"), "../../", with_district=True)
        self.assertIn("Dedina 57, okres Zvolen", row.replace("\u00a0", " "))
        self.assertIn("Dedinská 5, Dedina", bp.row(place(5, address="Dedinská 5", obec="Dedina", okres="Zvolen"), "../../").replace("\u00a0", " "))

    def test_no_phone_numbers(self):
        """Search engines would list them next to people's names; on the map they are one click away."""
        self.assertNotIn("900", bp.row(place(5, phone="+421 900 111 222"), "../../"))

    def test_a_certificate_is_no_promise_of_a_shop(self):
        """A certified producer says what it makes, a checked one says how it sells."""
        self.assertIn("Vyrábajú: med", bp.row(place(5, bio=True, cert="SK-BIO-1", source="traces", products="med"), "../../"))
        row = bp.row(place(5, bio=True, cert="SK-BIO-1", source="traces", products="med", checked="2026-12-01", how="Predaj z dvora v piatok"), "../../")
        self.assertIn("overené", row)
        self.assertIn("Predaj z dvora v piatok", row)
        self.assertNotIn("Vyrábajú", row)

    def test_old_entries_say_so(self):
        """Edited last by a person in 2017."""
        self.assertIn("údaje z roku 2017", bp.row(place(5, osm_edited="2017-05-01"), "../../"))
        self.assertNotIn("údaje z roku", bp.row(place(5, osm_edited="2025-05-01"), "../../"))

    def test_a_check_is_newer_than_an_old_entry(self):
        """We have read the seller's website since, so there is no warning; the same as on the card."""
        self.assertNotIn("overte", bp.row(place(5, osm_edited="2017-05-01", checked="2026-12-01", how="Predajňa na farme"), "../../"))

    def test_an_official_visit_is_newer_than_an_old_entry(self):
        """A vending machine mapped in 2012 that an inspector visited this year; the same as on the card."""
        row = bp.row(place(5, "vending", osm_edited="2012-05-01", seen="2026-12-15", how="Mliečny automat družstva Vzor"), "../../").replace("\u00a0", " ")
        self.assertIn("Posledná úradná kontrola 15. 12. 2026", row)
        self.assertNotIn("overte", row)
        self.assertNotIn("overené", row)

    def test_a_certificate_that_ends_soon_shows_its_last_day(self):
        """The card hides the badge on that day, but these pages stay as they are until the next refresh."""
        row = lambda expires: bp.row(place(5, bio=True, cert="SK-BIO-1", source="traces", cert_expires=expires), "../../", updated="2026-12-26").replace("\u00a0", " ")
        self.assertIn("Certifikát BIO platí do 6. 1. 2027.", row("2027-01-06"))
        self.assertNotIn("platí do", row("2027-12-31"))

    def test_an_offer_is_an_offer(self):
        """Only a certificate leaves open whether somebody sells directly; a shop or a producer's own website does not."""
        for source in ("osm", "web", "svps"):
            self.assertIn("Ponuka: med", bp.row(place(5, source=source, products="med"), "../../"))


class DrawingTest(unittest.TestCase):
    """The small maps."""

    def test_a_border_gets_simpler_but_keeps_its_corners(self):
        """Points on a straight line go."""
        ring = [[0, 0], [1, 0.00001], [2, 0], [2, 1], [2, 2], [0, 2], [0, 0]]
        self.assertEqual(bp.simpler(ring, 0.01), [[0, 0], [2, 0], [2, 2], [0, 2], [0, 0]])

    def test_dots_lie_inside_the_picture(self):
        """And have the colour of their group."""
        svg = ET.fromstring(bp.drawing([SQUARE], [place(5, "winery"), place(35)], label="Mapa"))
        w, h = (float(x) for x in svg.get("viewBox").split()[2:])
        dots = [e for e in svg.iter() if e.tag.endswith("circle")]
        self.assertEqual([d.get("class") for d in dots], ["g-wine", "g-farms"])
        self.assertTrue(all(0 < float(d.get("cx")) < w and 0 < float(d.get("cy")) < h for d in dots))


class SameEverywhereTest(unittest.TestCase):
    """The pages, the map and the published data say the same."""

    def test_the_words_for_opening_hours(self):
        """scripts/build_pages.py HOURS and site/hours.js WORDS_SK are two copies of one list."""
        script = (ROOT / "site/hours.js").read_text(encoding="utf-8")
        block = script[script.index("WORDS_SK = {"):]
        self.assertEqual(dict(re.findall(r'"?([\w/]+)"?: "([^"]+)"', block[:block.index("};")])), bp.HOURS)

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_all_opening_hours_read_the_same(self):
        """On the card (site/hours.js words) and on the district pages (hours), for every place that has them."""
        times = sorted({p["hours"] for p in bp.inputs()[0] if p.get("hours")})
        code = f"require({json.dumps(str(ROOT / 'site/hours.js'))}); console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0)).map((t) => AlecoHours.words(t))))"
        on_the_card = json.loads(subprocess.run(["node", "-e", code], input=json.dumps(times), capture_output=True, text=True, check=True).stdout)
        self.assertEqual([bp.hours(t) for t in times], on_the_card)
        self.assertEqual([t for t in on_the_card if re.search(r"\b(Mo|Tu|We|Th|Fr|Sa|Su|PH|off|closed|open|week|May|Oct)\b", t)], [], "still English")

    def test_the_published_pages_come_from_the_published_data(self):
        """Somebody rebuilt the map without the pages, or changed a page by hand: run scripts/build_pages.py."""
        with tempfile.TemporaryDirectory() as folder:
            new = Path(folder)
            bp.build(*bp.inputs(), new, *bp.stamps())
            for part in ("okres", "produkt", "sitemap.xml"):
                written, published = ({p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
                                       for p in ([root / part] if (root / part).is_file() else (root / part).rglob("*.html"))} for root in (new, ROOT / "site"))
                self.assertEqual(sorted(written), sorted(published), part)
                self.assertEqual([path for path in written if written[path] != published[path]], [], "out of date")


class SiteTest(unittest.TestCase):
    """All pages of a made-up country."""

    @classmethod
    def setUpClass(cls):
        """Seven places in Levice, five in Bratislava, two in Snina."""
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.site = Path(cls.folder.name)
        cls.places = ([place(i, buy=["mlieko"]) for i in range(5)] + [place(5, "winery", buy=["vino"]), place(6, "bakery", buy=["pecivo"])]
                      + [place(10 + i, "bakery", "Bratislava " + "I" * (1 + i % 3), kraj="Bratislavský", buy=["pecivo"]) for i in range(5)]
                      + [place(20 + i, "farm", "Snina", kraj="Prešovský", buy=["mlieko"]) for i in range(2)])
        cls.borders = [{"level": "6", "name": f"okres {o}", "rings": [SQUARE]} for o in ("Levice", "Snina", "Bratislava I", "Bratislava II", "Bratislava III")]
        (cls.site / "okres/zanikol").mkdir(parents=True)
        (cls.site / "okres/zanikol/index.html").write_text("an old page")
        cls.write()

    @classmethod
    def write(cls):
        """Build all pages."""
        bp.build(cls.places, cls.borders, [["Šahy", "Levice", 18.1, 48.1]], cls.site, "2026-12-26", versions={"style.css": "11", "pages.css": "1"})

    def test_a_second_run_touches_only_what_changed(self):
        """Files that are deleted and written again come back from iCloud as "index 2.html"; such copies go with the next run."""
        same, changed, copy = (self.site / f"okres/levice/{name}" for name in ("index.html", "../bratislava/index.html", "index 2.html"))
        os.utime(same, (1, 1))
        changed.write_text("spoiled")
        copy.write_text("a copy")
        self.write()
        self.assertEqual(same.stat().st_mtime, 1)
        self.assertIn("Bratislava", changed.read_text(encoding="utf-8"))
        self.assertFalse(copy.exists())

    def read(self, path):
        """One written page."""
        return (self.site / path).read_text(encoding="utf-8")

    def test_districts_with_five_places_get_a_page(self):
        """Snina has two places and is only in the overview; a page that is no longer needed goes."""
        self.assertEqual(sorted(p.parent.name for p in self.site.glob("okres/*/index.html")), ["bratislava", "levice"])
        self.assertIn("Snina", self.read("okres/index.html"))

    def test_a_district_lists_all_its_places(self):
        """Each once, and says how many of what."""
        page = self.read("okres/levice/index.html")
        self.assertEqual(sorted(re.findall(r"\?miesto=([\w-]+)", page)), sorted(p["id"] for p in self.places if p["okres"] == "Levice"))
        self.assertIn("5 fariem, 1 vinárstvo a 1 pekáreň", page)
        self.assertIn("<h1>Lokálne jedlo v\u00a0okrese Levice</h1>", page)

    def test_a_product_lists_all_its_places(self):
        """Also those from small districts."""
        self.assertEqual(sorted(re.findall(r"\?miesto=([\w-]+)", self.read("produkt/mlieko/index.html"))), sorted(p["id"] for p in self.places if "mlieko" in p["buy"]))

    def test_search_engines_find_every_page_once(self):
        """The site map names the front page, the farmers' page and everything written here."""
        urls = [e.text for e in ET.parse(self.site / "sitemap.xml").getroot().iter() if e.tag.endswith("loc")]
        written = {bp.SITE + p.parent.relative_to(self.site).as_posix() + "/" for p in self.site.glob("*/**/index.html")}
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(set(urls), written | {bp.SITE, bp.SITE + "pre-farmarov/"})

    def test_the_head_of_a_page(self):
        """Its own title and address; short enough to be shown whole in a search result."""
        titles = set()
        for path in self.site.glob("*/**/index.html"):
            page = path.read_text(encoding="utf-8")
            title, text = re.search(r"<title>(.*?)</title>", page).group(1), re.search(r'name="description" content="(.*?)"', page).group(1)
            self.assertLessEqual(len(title), 70, title)
            self.assertLessEqual(len(text), 165, text)
            self.assertIn(f'<link rel="canonical" href="{bp.SITE}{path.parent.relative_to(self.site).as_posix()}/">', page)
            titles.add(title)
        self.assertEqual(len(titles), len(list(self.site.glob("*/**/index.html"))))


if __name__ == "__main__":
    unittest.main()
