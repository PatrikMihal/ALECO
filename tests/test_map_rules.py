"""Checks the rules that decide what goes on the map, by running the real build on a small made-up country.

The made-up places below each stand for one rule in scripts/build_seed.py. The build runs once in a temporary folder
(no network, nothing in the project changes) and every test looks at what it published.

Run: python3 -m unittest discover tests
"""
import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_seed  # noqa: E402
import checks  # noqa: E402

TODAY = date.today()
VALID, YESTERDAY = (TODAY + timedelta(days=200)).isoformat(), (TODAY - timedelta(days=1)).isoformat()


class MadeUpAdmin:
    """Stands in for the real district borders: west is Bratislava, the middle is the Zvolen district, east is abroad."""
    levels = {}

    def lookup(self, x, y):
        """The region, district and municipality at a point."""
        if x < 17.2:
            return dict(kraj="Bratislavský", kraj_id="ba", okres="Bratislava V", obec="Bratislava-Petržalka", in_sk=True, town=True)
        if x > 22.6:
            return dict(kraj="", kraj_id="", okres="", obec="", in_sk=False, town=False)
        town = 19.1 < x < 19.2
        return dict(kraj="Banskobystrický", kraj_id="bb", okres="Zvolen", obec="Zvolen" if town else "Dedina", in_sk=True, town=town)


class MadeUpGeocoder:
    """Stands in for the online address search: every town in the made-up certificates has a fixed point."""
    requests = 0
    TOWNS = {"Dedina": (48.60, 19.50), "Zvolen": (48.57, 19.15), "Bratislava": (48.12, 17.10), "Horná": (48.80, 19.80)}

    def __init__(self, admin=None):
        """Takes the borders like the real one."""

    def locate(self, street, postal, city, kraj=""):
        """The point of a town, a little apart per street so that pins do not sit on each other."""
        lat, lon = self.TOWNS[city]
        return lat, lon + (sum(map(ord, street)) % 50) / 2000, "street"

    def save(self):
        """Nothing to keep."""


OSM = []  # the made-up OpenStreetMap places


def osm(name, lat=48.5, lon=None, version=3, **tags):
    """Add one OpenStreetMap place; places are 2 km apart unless a point is given. Returns its id on the map."""
    number = len(OSM) + 1
    lon = lon if lon is not None else 17.5 + number * 0.03
    OSM.append({"type": "node", "id": number, "lat": lat, "lon": lon, "version": version, "timestamp": "2026-05-01",
                "tags": {"name": name, **{k.replace("__", ":"): v for k, v in tags.items()}}})
    return f"osm-n{number}"


FARM = osm("Farma Dobrý dvor", shop="farm")
COOP = osm("COOP Jednota", shop="bakery")
FARMFOODS = [osm("Farmfoods", shop="farm") for _ in range(6)]
SHOP_CHAIN = [osm("Farmárske chuťovky", shop="farm") for _ in range(5)]
LOCAL_BAKERY = [osm("Pekáreň Ružička", shop="bakery") for _ in range(7)]
FOREIGN_BAKERY = osm("Lipóti Pékség", shop="bakery")
MORE_CHAINS = [osm("Naglreiter", shop="bakery"), osm("Pekárstvo Křižák", shop="bakery"), osm("Bistro Křižákovi", shop="bakery"),
               osm("Starý Otec", shop="bakery"), osm("Rohlík", shop="bakery", operator="HM Naglreiter s.r.o.")]
NOT_A_CHAIN = [osm("Pekáreň Križan", shop="bakery"), osm("Pekáreň u starého otca", shop="bakery")]
DOBROTA = osm("Dobrota", shop="bakery")
OTHER_DOBROTA = osm("Pekáreň u Dobroty", shop="bakery")
BIG_OPERATOR = osm("Chlebík", shop="bakery", operator="PENAM SLOVAKIA, a.s.")
BUTCHER = osm("Mäso Údeniny", shop="butcher")
FARM_BUTCHER = osm("Mäso z farmy Holý", shop="butcher")
FLEA_MARKET = osm("Blší trh", amenity="marketplace")
MARKET = osm("Trh pri kostole", amenity="marketplace")
PLACE_NAME = osm("Samota", place="farm")
MILK = osm("", amenity="vending_machine", vending="milk")
DRINKS = osm("Kávomat", amenity="vending_machine", vending="coffee")
TREES = osm("Vianočné stromčeky", produce="christmas_trees")
DELETED = osm("Farma Zmazaná", shop="farm")
RETAGGED = osm("Farma Prerobená", shop="farm", version=3)
TWICE_A = osm("Salaš Pod lesom", lat=48.71, lon=19.31, tourism="attraction", phone="+421 900 000 000")
TWICE_B = osm("Salaš Pod lesom", lat=48.7105, lon=19.3105, tourism="attraction")
CITY_SALAS = osm("Salaš Petržalka", lat=48.1, lon=17.1, amenity="restaurant")
ABROAD = osm("Farma Za hranicou", lon=22.7, shop="farm")
CLOSED = osm("Farma Zatvorená", shop="farm")
SELLS = osm("Farma Overená", shop="farm", opening_hours="Mo-Fr 08:00-16:00")
MOVED = osm("Farma Presunutá", shop="farm")
CERTIFIED_SHOP = osm("Eko sad", lat=48.61, lon=19.52, shop="farm", opening_hours="Mo-Fr 08:00-16:00")
WHOLESALE_SHOP = osm("Bio mlyn", lat=48.82, lon=19.83, shop="farm")
DEAD_WEB = osm("Farma Bez webu", shop="farm", website="https://mrtvy.example")
HUT = osm("Salaš pod Skalou", tourism="wilderness_hut", website="https://chaty.example/salas")
SHELTER = osm("Salaš Dolina", amenity="shelter", shelter_type="basic_hut")
SIGNPOST = osm("Salaš", tourism="information", information="guidepost")
SALAS_RESTAURANT = osm("Salaš Pri ceste", amenity="restaurant")
SALAS_SHOP = osm("Salaš Syrový", amenity="restaurant", shop="cheese")
SAID_CLOSED = [osm("Pekáreň Zavretá", shop="bakery", opening_hours="Mo-Su off"), osm("Pekáreň Skončila", shop="bakery", opening_hours="closed")]
FURNITURE = osm("Bazár", amenity="marketplace")
DEMOLISHED = osm("Salaš", shop="cheese", **{"demolished:building": "yes"})
CHERRIES = osm("Čerešňový sad", shop="farm", description="Čerešne a višne")
FRUIT_WINE = osm("Vinárstvo Malina Vzor", craft="winery", description="Ovocné víno, ovocné octy")
NEW_WEBSITE = osm("Jahodová farma", shop="farm", opening_hours="Mo-Su 06:00-18:00", website="https://stary.example", phone="+421 900 000 001")
WRONG_WEBSITE = osm("Pivnica pod Vzorom", craft="winery", website="https://sudy.example", opening_hours="Mo-Su 08:00-18:00")
OLD_ESHOP = osm("Salaš Vzorový", shop="cheese", website="https://mrtvy.example")
MAPPED_SINCE = osm("Farma Medzitým Zmapovaná", lat=48.75, lon=19.75, shop="farm")
INSPECTED = osm("", amenity="vending_machine", vending="milk")

ORGANIC = []  # the made-up organic certificates


def certificate(name, products, city="Dedina", street="Hlavná 1", expires=VALID, kinds="plants", person=False, activities="Production"):
    """Add one organic certificate with its product list. Returns its id on the map."""
    number = f"{len(ORGANIC) + 1:04d}"
    region = "Region of Bratislava" if city == "Bratislava" else "Region of Banská Bystrica"
    ORGANIC.append(dict(cert=f"SK-BIO-001.703-{number}.2026.001", operator_id=f"703-{number}", name=name, products=products, city=city,
                        street=street, expires=expires, kinds=kinds, person=person, activities=activities, region=region))
    return f"bio-703-{number}"


BIO_FARM = certificate("Zelená farma s.r.o.", ["Jablká", "Mrkva"], street="Lesná 7")
LAST_DAY = certificate("Posledný deň s.r.o.", ["Hrušky"], street="Lesná 8", expires=TODAY.isoformat())
EXPIRED = certificate("Prepadnutá farma s.r.o.", ["Jablká"], street="Lesná 9", expires=YESTERDAY)
SOLE_TRADER = certificate("Ján Vzorový", ["Med kvetový"], street="Lesná 10", person=True)
NO_LEGAL_FORM = certificate("Mária Vzorová", ["Jahody"], street="Lesná 11")
LOOKS_LIKE_COMPANY = certificate("Peter Vzorový - spol. hospodárenie", ["Jablká"], street="Lesná 17", person=True)
GRAIN = certificate("Agro Zrno s.r.o.", ["Pšenica letná", "Jačmeň"], street="Lesná 12")
IMPORTER = certificate("Káva Dovoz s.r.o.", ["Kávové zrná", "Kakao"], street="Lesná 13", kinds="processed_food", activities="Preparation")
JOINT_STOCK = certificate("Veľká mliekareň, a.s.", ["Syr údený", "Tvaroh", "Maslo"], street="Lesná 14", kinds="processed_food")
CITY_OFFICE = certificate("Farma so sídlom v meste s.r.o.", ["Jablká"], city="Bratislava", street="Obchodná 1")
SHARED = [certificate(f"Sad {w} s.r.o.", ["Slivky"], city="Zvolen", street="Námestie 5") for w in ("Prvý", "Druhý")]
FARM_ELSEWHERE = certificate("Statok za kopcom s.r.o.", ["Jablká"], city="Zvolen", street="Námestie 9")
SAME_AS_SHOP = certificate("Eko sad, s.r.o.", ["Jablká", "Hrušky", "Slivky"], street="Lesná 15")
WHOLESALE = certificate("Bio mlyn s.r.o.", ["Múka špaldová"], city="Horná", street="Lesná 16", kinds="processed_food")


def write_csv(path, rows, fields):
    """Write one of the build's input files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def write_inputs(root):
    """Lay out the made-up country the way the download scripts do."""
    for d in ("data/raw/geonames/places", "data/out", "data/checks", "site/data"):
        (root / d).mkdir(parents=True)
    (root / "data/raw/geonames/places/SK.txt").write_text("")
    (root / "data/raw/osm_sk.json").write_text(json.dumps({"elements": OSM}))
    (root / "data/raw/osm_meta.json").write_text(json.dumps({"current": {
        DELETED[4:]: {"deleted": True},
        RETAGGED[4:]: {"v": 4, "tags": {"disused:shop": "farm", "name": "Farma Prerobená"}, "human": "2026-06-01T10:00:00Z"},
        FARM[4:]: {"v": 3, "tags": {"shop": "farm"}, "human": "2015-04-02T10:00:00Z"}}}))
    write_csv(root / "data/out/inventory.csv", [
        dict(source="organic_eu", source_id=o["cert"], name=o["name"], category=f"organic_{o['kinds']}", consumer_relevant="True",
             is_person=str(o["person"]), postal="96001") for o in ORGANIC],
        ["source", "source_id", "name", "category", "consumer_relevant", "is_person", "postal", "ico", "region", "street", "municipality", "link"])
    write_csv(root / "data/out/organic_operators.csv", [dict(o, certificate=o["cert"], postal="96001") for o in ORGANIC],
              ["operator_id", "name", "street", "postal", "city", "region", "activities", "certificate", "expires"])
    (root / "data/out/organic_details.json").write_text(json.dumps({
        o["cert"]: {"products": [{"name": n, "tags": []} for n in o["products"]], "premises": []} for o in ORGANIC}))
    write_csv(root / "data/checks/places_checks.csv", [
        dict(id=CLOSED, status="closed"),
        dict(id=SELLS, status="sells", how="Predajňa na farme: vajcia, zemiaky", checked="2026-12-01", website="https://overena.example",
             hours="Fr 14:00-18:00"),
        dict(id=MOVED, status="unclear", lat="48.9", lon="19.9", address="Nová 3"),
        dict(id=FARM_ELSEWHERE, status="sells", how="Predaj na farme: jablká", checked="2026-12-26", lat="48.9", lon="19.7", address="Dedina 424",
             precision="village"),
        dict(id=FURNITURE, status="not_local"),
        dict(id=WRONG_WEBSITE, status="unclear", website="-", hours="-"),
        dict(id=NEW_WEBSITE, status="sells", how="Samozber v sezóne: jahody", checked="2026-12-01", website="https://novy.example", hours="-"),
        dict(id=OLD_ESHOP, status="unclear", website="https://hlavny.example"),
        dict(id=INSPECTED, status="registered", how="Mliečny automat družstva Vzor: čerstvé mlieko", seen="2026-11-03",
             source="https://svps.sk/prevadzky-za-subjekt/?ico=2", checked="2026-12-26"),
        dict(id=WHOLESALE, status="wholesale")], checks.FIELDS)
    write_csv(root / "data/checks/added_places.csv", [
        dict(id="web-farma-u-nas", source="web", name="Farma U nás", category="farm", how="E-shop, odber po dohode: syry", address="52", obec="Dedina",
             lat="48.7", lon="19.65", precision="exact", website="https://unas.example", phone="+421 900 000 002", checked="2026-12-26", note="secret"),
        dict(id="svps-1", source="svps", name="Mliečny automat", category="vending", label="Mliečny automat", address="Hlavná 5", obec="Dedina",
             lat="48.72", lon="19.65", precision="exact", seen="2026-12-15", source_url="https://svps.sk/prevadzky-za-subjekt/?ico=1"),
        dict(id="svps-2", source="svps", name="Farma medzitým zmapovaná", category="farm", lat="48.7504", lon="19.7503", precision="exact")],
        build_seed.ADDED_FIELDS)
    write_csv(root / "data/checks/notes_en.csv", [dict(sk="Predajňa na farme: vajcia, zemiaky", en="Shop at the farm: eggs, potatoes")], ["sk", "en"])
    write_csv(root / "data/checks/websites.csv", [dict(url="https://mrtvy.example", ok="0", reason="domain does not exist")],
              ["url", "ok", "status", "final_url", "title", "reason", "checked"])


class MapRulesTest(unittest.TestCase):
    """What a visitor finds on the map, and what never gets there."""

    @classmethod
    def setUpClass(cls):
        """Run the real build once on the made-up country."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_inputs(root)
            with mock.patch.multiple(build_seed, ROOT=root, Admin=MadeUpAdmin, Geocoder=MadeUpGeocoder), \
                    contextlib.redirect_stdout(io.StringIO()):
                build_seed.main()
            cls.text = (root / "site/data/places.geojson").read_text()
            cls.csv = list(csv.DictReader(io.StringIO((root / "site/data/places.csv").read_text())))
            cls.private = (root / "data/out/outreach_slovakia.csv").read_text()
        cls.map = {f["properties"]["id"]: {**f["properties"], "at": f["geometry"]["coordinates"]} for f in json.loads(cls.text)["features"]}

    def on_map(self, *ids):
        """All of these places are published."""
        self.assertEqual([i for i in ids if i not in self.map], [], "missing from the map")

    def not_on_map(self, *ids):
        """None of these places is published."""
        self.assertEqual([self.map[i]["name"] for i in ids if i in self.map], [], "should not be on the map")

    def test_farm_shops_markets_and_milk_machines_are_on_the_map(self):
        """The basic places people look for."""
        self.on_map(FARM, MARKET, MILK, FARM_BUTCHER)
        self.assertEqual(self.map[MILK]["name"], "Mliečny automat")

    def test_a_note_brings_its_english_text(self):
        """From data/checks/notes_en.csv; a note without one stays Slovak on the English page."""
        self.assertEqual(self.map[SELLS]["how_en"], "Shop at the farm: eggs, potatoes")
        self.assertNotIn("how_en", self.map[NEW_WEBSITE])

    def test_retail_chains_and_big_companies_stay_off(self):
        """COOP Jednota, a big company's bakery and a farm-shop chain with five shops."""
        self.not_on_map(COOP, BIG_OPERATOR, *SHOP_CHAIN)

    def test_foreign_bakery_chains_stay_off(self):
        """Hungarian Lipóti, Austrian Naglreiter, Czech Křižák, and the grocery chain Starý Otec, whatever the shop is mapped as."""
        self.not_on_map(FOREIGN_BAKERY, *MORE_CHAINS)
        self.on_map(*NOT_A_CHAIN)

    def test_local_chains_stay_on(self):
        """A local bakery with seven shops, and Farmfoods, the shops of ten Slovak farm companies."""
        self.on_map(*LOCAL_BAKERY, *FARMFOODS)

    def test_only_the_big_dobrota_goes(self):
        """Shops named just "Dobrota" belong to a big company; another bakery with the word in its name does not."""
        self.not_on_map(DOBROTA)
        self.on_map(OTHER_DOBROTA)

    def test_places_that_do_not_sell_local_food_stay_off(self):
        """An ordinary butcher, a flea market, a place name, a coffee machine, Christmas trees."""
        self.not_on_map(BUTCHER, FLEA_MARKET, PLACE_NAME, DRINKS, TREES)

    def test_places_deleted_or_changed_in_openstreetmap_go(self):
        """Someone reported them gone after the map file was made."""
        self.not_on_map(DELETED, RETAGGED)

    def test_a_place_mapped_twice_appears_once(self):
        """The entry with more details stays."""
        self.on_map(TWICE_A)
        self.not_on_map(TWICE_B)

    def test_salas_restaurants_in_the_city_and_places_abroad_stay_off(self):
        """A salaš in Petržalka is a restaurant; a farm behind the border is not Slovak."""
        self.not_on_map(CITY_SALAS, ABROAD)

    def test_huts_and_signposts_called_salas_stay_off(self):
        """In the mountains "salaš" is often just an empty hut for hikers; nobody sells cheese there."""
        self.not_on_map(HUT, SHELTER, SIGNPOST)

    def test_a_salas_restaurant_promises_no_cheese(self):
        """Unless it is also mapped as a shop, or somebody checked it."""
        self.assertEqual((self.map[SALAS_RESTAURANT]["label"], self.map[SALAS_RESTAURANT].get("buy")), ("Salaš s reštauráciou", None))
        self.assertEqual((self.map[SALAS_SHOP].get("label", ""), self.map[SALAS_SHOP]["buy"]), ("", ["syr"]))

    def test_the_date_is_the_last_edit_by_a_person(self):
        """A robot's edit in 2026 must not make a place last seen in 2015 look fresh."""
        self.assertEqual(self.map[FARM]["osm_edited"][:4], "2015")

    def test_organic_companies_with_a_valid_certificate_get_the_badge(self):
        """Also on the last day of the certificate."""
        self.on_map(BIO_FARM, LAST_DAY)
        self.assertTrue(self.map[BIO_FARM]["bio"] and self.map[LAST_DAY]["bio"])
        self.assertEqual(self.map[BIO_FARM]["cert"], "SK-BIO-001.703-0001.2026.001")

    def test_expired_certificates_are_not_published(self):
        """The certificate ended yesterday."""
        self.not_on_map(EXPIRED)

    def test_private_persons_are_never_published(self):
        """Not a sole trader from the company register (even with a company-like name), and not a name without a company form."""
        self.not_on_map(SOLE_TRADER, NO_LEGAL_FORM, LOOKS_LIKE_COMPANY)
        for name in ("Ján Vzorový", "Mária Vzorová", "Peter Vzorový"):
            self.assertNotIn(name, self.text)
            self.assertNotIn(name, str(self.csv))
            self.assertIn(name, self.private)

    def test_grain_farms_importers_and_joint_stock_dairies_stay_off(self):
        """Buyers cannot get anything from them directly."""
        self.not_on_map(GRAIN, IMPORTER, JOINT_STOCK)

    def test_office_addresses_stay_off(self):
        """A farm registered in Bratislava, and two companies at one address in a town."""
        self.not_on_map(CITY_OFFICE, *SHARED)

    def test_a_certified_farm_shop_is_one_place_with_the_badge(self):
        """The certificate joins the shop on the map, which keeps its own point and hours."""
        self.not_on_map(SAME_AS_SHOP)
        shop = self.map[CERTIFIED_SHOP]
        self.assertTrue(shop["bio"])
        self.assertEqual((shop["at"], shop["hours"]), ([19.52, 48.61], "Mo-Fr 08:00-16:00"))

    def test_checked_places(self):
        """Closed goes, "sells" gets its line and date, a wrong pin moves, a wholesaler's own shop stays."""
        self.not_on_map(CLOSED, WHOLESALE)
        self.assertEqual((self.map[SELLS]["how"], self.map[SELLS]["checked"]), ("Predajňa na farme: vajcia, zemiaky", "2026-12-01"))
        self.assertEqual(self.map[SELLS]["website"], "https://overena.example")
        self.assertEqual(self.map[SELLS]["hours"], "Fr 14:00-18:00")  # the seller's own hours beat OpenStreetMap's
        self.assertEqual((self.map[MOVED]["at"], self.map[MOVED]["address"]), ([19.9, 48.9], "Nová 3"))
        self.on_map(WHOLESALE_SHOP)

    def test_a_farm_far_from_its_office(self):
        """The pin goes to the farm, the town and postcode of the office go away, and the card says when only the village is known."""
        farm = self.map[FARM_ELSEWHERE]
        self.assertEqual((farm["at"], farm["address"], farm["city"], farm["obec"], farm.get("postcode"), farm["precision"]),
                         ([19.7, 48.9], "Dedina 424", "Dedina", "Dedina", None, "village"))
        self.assertEqual(self.map[MOVED]["precision"], "exact")

    def test_the_sellers_own_website_wins(self):
        """What a check found there replaces the old website; "-" takes away opening hours that no longer hold."""
        place = self.map[NEW_WEBSITE]
        self.assertEqual((place["website"], place["phone"], "hours" in place), ("https://novy.example", "+421 900 000 001", False))

    def test_a_website_found_by_hand_replaces_a_dead_one(self):
        """Also when it does not say whether they sell directly: the producer still has a website, so there is no warning."""
        place = self.map[OLD_ESHOP]
        self.assertEqual((place.get("website"), "web_dead" in place, "checked" in place), ("https://hlavny.example", False, False))

    def test_a_wrong_website_goes_without_a_warning(self):
        """The link led to somebody else, which says nothing about whether the place still exists."""
        place = self.map[WRONG_WEBSITE]
        self.assertFalse({"website", "hours", "web_dead"} & set(place), place)

    def test_places_that_somebody_marked_as_closed_go(self):
        """Opening hours "off" or "closed" in OpenStreetMap mean that the shop has ended."""
        self.not_on_map(*SAID_CLOSED)

    def test_places_whose_building_is_gone(self):
        """OpenStreetMap keeps the shop tag on the outline of a demolished building."""
        self.not_on_map(DEMOLISHED)

    def test_fruit_and_fruit_wine_are_not_the_same(self):
        """Cherries are fruit; somebody who looks for fruit does not want fruit wine or vinegar."""
        self.assertEqual(self.map[CHERRIES]["buy"], ["ovocie"])
        self.assertEqual(self.map[FRUIT_WINE]["buy"], ["vino"])

    def test_a_check_can_take_any_place_off(self):
        """A market with second-hand furniture."""
        self.not_on_map(FURNITURE)

    def test_places_added_by_hand(self):
        """From the producer's own website or the food register, unless OpenStreetMap has the place by now."""
        web, machine = self.map["web-farma-u-nas"], self.map["svps-1"]
        self.assertEqual((web["source"], web["buy"], web["checked"], web["okres"]), ("web", ["syr"], "2026-12-26", "Zvolen"))
        self.assertEqual((machine["source"], machine["buy"], machine["seen"], "checked" in machine), ("svps", ["mlieko"], "2026-12-15", False))
        self.assertEqual((machine["register"], "register" in web), ("https://svps.sk/prevadzky-za-subjekt/?ico=1", False))
        self.assertNotIn("note", web)
        self.on_map(MAPPED_SINCE)
        self.not_on_map("svps-2")

    def test_the_food_register_confirms_an_old_entry(self):
        """The card can then say when an inspector was there, which is not the same as our own look at their website."""
        machine = self.map[INSPECTED]
        self.assertEqual((machine["seen"], machine["register"]), ("2026-11-03", "https://svps.sk/prevadzky-za-subjekt/?ico=2"))
        self.assertEqual((machine["source"], machine["how"], "checked" in machine), ("osm", "Mliečny automat družstva Vzor: čerstvé mlieko", False))

    def test_dead_websites_are_dropped_and_marked(self):
        """The card can then warn that the place may have closed."""
        self.assertNotIn("website", self.map[DEAD_WEB])
        self.assertTrue(self.map[DEAD_WEB]["web_dead"])

    def test_fillings_of_cakes_do_not_count(self):
        """A cottage cheese strudel does not make a bakery a place for milk; what the bakery says it sells besides does."""
        bakery = {"category": "bakery", "name": "Pekáreň", "products": "Tvarohový závin, Slivkový koláč, Cibuľový chlieb"}
        self.assertEqual(build_seed.buy_groups(bakery), ["pecivo"])
        self.assertEqual(build_seed.buy_groups({**bakery, "how": "Pekáreň s predajom: chlieb; v sezóne marhule"}), ["ovocie", "pecivo"])

    def test_what_you_can_buy(self):
        """From the type of place, the certificate and the note of the check; unknown stays empty."""
        self.assertEqual(self.map[LOCAL_BAKERY[0]]["buy"], ["pecivo"])
        self.assertEqual(self.map[BIO_FARM]["buy"], ["ovocie", "zelenina"])
        self.assertEqual(self.map[SELLS]["buy"], ["vajcia", "zelenina"])
        self.assertNotIn("buy", self.map[MARKET])

    def test_both_public_files_agree_and_hold_no_working_fields(self):
        """The CSV lists the same places as the map, and nothing private slips through."""
        self.assertEqual(sorted(r["id"] for r in self.csv), sorted(self.map))
        self.assertEqual({k for p in self.map.values() for k in p if k.startswith("_") or k == "ico"}, set())


class HouseNumberTest(unittest.TestCase):
    """Addresses in villages without streets."""

    def test_a_bare_number_gets_the_name_of_the_village(self):
        """OpenStreetMap and certificates often hold only the number; the card showed "57, Čremošné"."""
        for address, expected in (("57", "Čremošné 57"), ("č. 186", "Čremošné 186"), ("č.d. 12/A", "Čremošné 12/A"), ("Hlavná 5", "Hlavná 5"),
                                  ("Čremošné č.20", "Čremošné 20"), ("Čremošné - 384", "Čremošné 384"), (" Čremošné 132", "Čremošné 132"), ("Čremošné", "Čremošné"), (" -", ""),
                                  ("Čremošné 57", "Čremošné 57"), ("29. augusta 3", "29. augusta 3"), ("", ""), (None, "")):
            self.assertEqual(build_seed.full_address(address, "Čremošné"), expected)


class CertifiedProductsTest(unittest.TestCase):
    """What the product list of an organic certificate means for a shopper."""

    def test_plant_milk_and_cocoa_butter_are_no_dairy(self):
        """They only sound like it."""
        place = {"name": "Dobroty s.r.o.", "category": "producer", "products": "Kokosové mlieko sušené, Kakaové maslo, Sójový jogurt, Telacie mliečko"}
        self.assertEqual(build_seed.buy_groups(place), [])
        self.assertEqual(build_seed.buy_groups({**place, "products": "Ovčie mlieko, Kakaové maslo"}), ["mlieko"])

    def test_names_as_a_shopper_would_say_them(self):
        """Without varieties, translations, quality marks and the legal description of a wine."""
        for raw, wanted in {
            "Chardonnay, organic wine, bez zemepisného označenia, biele suché,…": "Chardonnay",
            "Rizling vlašský, biele, suché, ročník": "Rizling vlašský",
            "Ríbezle - biela, červená": "Ríbezle - biela, červená",
            "Paprika ročná - čili /Damián/ Annual pepper - chili /Damián/…": "Paprika ročná - čili",
            "Medveďák Jablkovica Prim 0,35l,…": "Medveďák Jablkovica Prim 0,35l",
            "Špaldová celozrnná vianočka - A": "Špaldová celozrnná vianočka",
            "Šťava z červenej repy, 100 % bio": "Šťava z červenej repy, 100 % bio",
        }.items():
            self.assertEqual(build_seed.nice(raw), wanted)

    def test_sports_gels_are_no_local_food(self):
        """A maker of energy gels has a certificate too, but its ingredients come from the tropics."""
        products = [{"name": n} for n in ("Chimpanzee Energy Gel Aronia", "Alpen Power Isodrink", "Alpen Power Organic Energy Gel Apple", "Pestrec mariánsky")]
        self.assertEqual(build_seed.classify({"name": "Gély s.r.o."}, products, ["processed_food"], "Preparation; Production")[0], "industrial")

    def test_products_made_for_shop_chains_are_not_shown(self):
        """You cannot buy them from the farm; the rest of its list is what counts."""
        names = ["Špargľa biela", "BILLA BIO ŠPARGĽA BIELA", "METRO Chef Bio špargľa", "Mlieko 1 L PET BIEDRONKA / Organic milk", "Jahody"]
        self.assertEqual(build_seed.summarize_products([{"name": n} for n in names]), "Špargľa biela, Jahody")
        self.assertEqual(build_seed.summarize_products([{"name": "COOP Jednota BIO Šípka"}]), "COOP Jednota BIO Šípka")


if __name__ == "__main__":
    unittest.main()
