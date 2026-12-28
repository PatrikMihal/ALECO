"""Checks the data the site publishes right now (site/data/), so that a bad refresh never goes online.

Run: python3 -m unittest discover tests
"""
import csv
import json
import re
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import checks  # noqa: E402

CHAINS = ["coop", "jednota", "lidl", "kaufland", "billa", "tesco", "penam", "fornetti", "lipóti", "minit", "môj obchod", "pek-snack",
          "střelná", "crocus", "anker", "milk-agro", "topec"]
SLOVAK_WORDS = re.compile(r"\b(predaj|výrob|chlieb|pečiv|syr(?!up)|mliek|mlieč|vajc|mäs|ovocie|zelenin|družstv|pekár|automat|víno|stánok|objedn|odber)", re.I)
COMPANY_FORM = re.compile(r"s\. ?r\. ?o|spol|a\. ?s\.|družstv|v\. ?o\. ?s|k\. ?s\.|o\. ?z\.|n\. ?o\.|z\. ?s\.|\bsro\b|\bspp\b", re.I)


class PublishedDataTest(unittest.TestCase):
    """What the page, the CSV and every link preview are built from."""

    @classmethod
    def setUpClass(cls):
        """Read the published files once."""
        cls.data = json.loads((ROOT / "site/data/places.geojson").read_text(encoding="utf-8"))
        cls.places = [f["properties"] for f in cls.data["features"]]
        cls.app = (ROOT / "site/app.js").read_text(encoding="utf-8")

    def none(self, wrong, why):
        """No place breaks this rule; the message names the first ones that do."""
        self.assertEqual([f"{p['id']} {p.get('name')}" for p in wrong][:10], [], why)

    def test_every_place_has_a_name_a_kind_and_a_district(self):
        """Without them it cannot be listed or found."""
        self.none([p for p in self.places if not all(p.get(k, "").strip() for k in ("id", "name", "category", "okres", "kraj"))], "incomplete")

    def test_no_address_is_a_bare_house_number(self):
        """Villages without streets number their houses: "Čremošné 57" finds the house, "57" alone says nothing."""
        self.none([p for p in self.places if re.fullmatch(r"(č\.? ?)?\d+[a-z]?(/\d+[a-z]?)?", p.get("address", ""), re.I)], "the village is missing")

    def test_every_place_is_in_slovakia(self):
        """Longitude first, as GeoJSON wants it: a swapped pair would land in Africa."""
        self.none([f["properties"] for f in self.data["features"]
                   if not (16.8 < f["geometry"]["coordinates"][0] < 22.6 and 47.7 < f["geometry"]["coordinates"][1] < 49.65)], "outside Slovakia")

    def test_every_place_is_there_once(self):
        """One id, one place."""
        ids = [p["id"] for p in self.places]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(self.data["metadata"]["count"], len(ids))

    def test_no_retail_chain_or_foreign_bakery(self):
        """Patrik's rule: support local ones."""
        self.none([p for p in self.places if any(re.search(rf"\b{re.escape(c)}\b", p["name"], re.I) for c in CHAINS)], "chain")

    def test_every_badge_has_a_certificate_that_was_valid_when_the_data_was_made(self):
        """The page itself hides a badge once the certificate ends."""
        made = self.data["metadata"]["generated"]
        self.none([p for p in self.places if p["bio"] and not (re.fullmatch(r"SK-BIO-\d{3}\.\d{3}-\d{7}\.\d{4}\.\d{3}", p.get("cert", "")) and p.get("cert_expires", "") >= made)], "badge without a valid certificate")
        self.none([p for p in self.places if p.get("cert") and not p["bio"]], "certificate without a badge")

    def test_only_companies_come_from_the_register(self):
        """Private persons are published only after they agree."""
        self.none([p for p in self.places if p["source"] == "traces" and not COMPANY_FORM.search(p["name"])], "looks like a private person")

    def test_the_page_knows_every_kind_and_product(self):
        """A kind without a colour or a product without a button would break the page."""
        groups = self.app[self.app.index("CAT_GROUP = {"):]
        kinds = set(re.findall(r"(\w+):", groups[:groups.index("};")]))
        self.assertEqual({p["category"] for p in self.places} - kinds, set())
        products = {b for p in self.places for b in p.get("buy", [])}
        self.assertEqual({b for b in products if f'id: "{b}"' not in self.app}, set())

    def test_links_are_links(self):
        """A website can be opened as it is written."""
        self.none([p for p in self.places if p.get("website") and not re.fullmatch(r"(https?://)?[^\s/]+\.[^\s]{2,}", p["website"].split(";")[0].strip())], "broken link")

    def test_checked_places_say_how_they_sell(self):
        """The green line on the card needs both the text and a date: of our check or of the food inspectors' last visit."""
        self.none([p for p in self.places if bool(p.get("checked") or p.get("seen")) != bool(p.get("how"))], "text or date missing")
        self.none([p for p in self.places if p.get("checked", "") > date.today().isoformat()], "checked in the future")

    def test_every_note_can_be_read_in_english(self):
        """A new note in data/checks needs a row in data/checks/notes_en.csv: the Slovak text and the English one."""
        self.none([p for p in self.places if p.get("how") and not p.get("how_en")], "no English text")
        self.none([p for p in self.places if SLOVAK_WORDS.search(p.get("how_en", ""))], "Slovak left in the English text")
        hours = re.compile(r"\d+(?::\d\d)?")
        self.none([p for p in self.places if p.get("how_en") and sorted(hours.findall(p["how"])) != sorted(hours.findall(p["how_en"]))], "other numbers or hours")

    def test_no_private_working_fields(self):
        """Company numbers, notes and other working fields stay out of the public files."""
        allowed = {"id", "name", "category", "label", "bio", "address", "postcode", "city", "hours", "phone", "website", "products", "premises",
                   "precision", "source", "osm_edited", "cert", "cert_expires", "obec", "okres", "kraj", "kraj_id", "checked", "how", "web_dead",
                   "buy", "approx", "seen", "register", "how_en"}
        self.assertEqual({k for p in self.places for k in p} - allowed, set())

    def test_places_added_by_hand_are_complete(self):
        """data/checks/added_places.csv: each row says what it is, where it stands, how they sell and where we read it."""
        with open(ROOT / "data/checks/added_places.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        for r in rows:
            self.assertIn(r["source"], ("web", "svps"), r["id"])
            self.assertTrue(r["id"].startswith(r["source"] + "-"), r["id"])
            self.assertTrue(all(r[k] for k in ("name", "category", "obec", "lat", "lon", "precision", "source_url")), r["id"])
            self.assertTrue(16.8 < float(r["lon"]) < 22.6 and 47.7 < float(r["lat"]) < 49.65, r["id"])
            self.assertTrue(r["checked"] and r["how"] if r["source"] == "web" else r["seen"], r["id"])
            self.assertTrue(not r["hours"] or checks.HOURS.fullmatch(r["hours"]), r["id"])

    def test_the_food_register_is_named_with_the_day_of_the_visit(self):
        """Its page about the company (without the results of inspections) and a visit in the last two years."""
        for p in self.places:
            if p["source"] == "svps" or p.get("seen") or p.get("register"):
                self.assertRegex(p.get("register", ""), r"^https://svps\.sk/prevadzky-za-subjekt/\?ico=\d{8}$", p["id"])
                self.assertGreater(p.get("seen", ""), "2025-01-01", p["id"])
                self.assertTrue(p.get("how"), p["id"])

    def test_old_links_lead_to_places_on_the_map(self):
        """site/data/moved.json: numbers that are gone, and where the place is now."""
        moved, ids = json.loads((ROOT / "site/data/moved.json").read_text(encoding="utf-8")), {p["id"] for p in self.places}
        self.assertEqual({old: new for old, new in moved.items() if old in ids or new not in ids}, {})

    def test_every_source_is_explained(self):
        """The card names where a place comes from: OpenStreetMap, the organic register, the producer's own website or the food register."""
        self.assertEqual({p["source"] for p in self.places} - set(re.findall(r'source === "(\w+)"', self.app)), set())

    def test_the_csv_lists_the_same_places(self):
        """Two files, one truth."""
        with open(ROOT / "site/data/places.csv", encoding="utf-8") as f:
            self.assertEqual(sorted(r["id"] for r in csv.DictReader(f)), sorted(p["id"] for p in self.places))

    def test_every_village_can_be_searched(self):
        """Slovakia has about 2,900 municipalities."""
        villages = json.loads((ROOT / "site/data/obce.json").read_text(encoding="utf-8"))
        self.assertGreater(len(villages), 2850)
        self.assertEqual([v for v in villages if not (16.8 < v[2] < 22.6 and 47.7 < v[3] < 49.65)], [])


if __name__ == "__main__":
    unittest.main()
