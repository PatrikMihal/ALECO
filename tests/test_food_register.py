"""Checks the reader of the public food register (scripts/food_register.py) on small copies of its pages.

Run: python3 -m unittest tests.test_food_register
"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import food_register as fr  # noqa: E402

COMPANY = """<main><h1>Poľnohospodárske družstvo Lovčica - Trubín</h1><table><thead><tr><th>Prevádzka</th><th>Ulica</th><th>Obec</th>
<th>Okres</th><th>RVPS</th></tr></thead><tbody><tr><td><a
href="https://www.svps.sk/wdev/uradne-kontroly-v-prevadzke/?pid=93128547" title="Prevádzka Automat na mlieko">Automat na mlieko</a></td>
<td>M.R. Štefánika 1</td><td>Žiar nad Hronom</td><td>Žiar nad Hronom</td><td>ZH</td></tr>
<tr><td><a href="https://www.svps.sk/wdev/uradne-kontroly-v-prevadzke/?pid=11" title="x">Produkčné hospodárstvo &amp; predaj z dvora</a></td>
<td></td><td>Látky</td><td>Detva</td><td>ZV</td></tr></tbody></table></main>"""
VISITS = """<main>Názov prevádzkarne: Automat na mlieko <table><tr><td>2023-04-25</td><td>25.04.2023</td><td>Bez nedostatkov</td></tr>
<tr><td>2026-12-15</td><td>15.12.2026</td><td>Bez nedostatkov</td></tr><tr><td>2025-10-17</td><td>17.10.2025</td></tr></table></main>"""
MONTH = """<script>jQuery(function($){var data=[{"datum_kontroly":"2026-12-15","prevadzka_link":"<a target=\\"_blank\\" href=\\"https:\\/\\/svps.sk\\/uradne-kontroly-v-prevadzke\\/?pid=93128547#ZH1\\" title=\\"Automat\\">Automat na mlieko<\\/a>",
"ulica":"M.R. \\u0160tef\\u00e1nika 1","obec":"\\u017diar nad Hronom","vysledok":"Bez nedostatkov","subjekt":"PD","ico":"00210447"}];var tableSelector="#tab";</script>"""


class Pages(unittest.TestCase):
    def test_a_company_page_gives_all_its_establishments(self):
        rows = fr.establishments(COMPANY)
        self.assertEqual(rows[0], {"pid": "93128547", "name": "Automat na mlieko", "street": "M.R. Štefánika 1",
                                   "obec": "Žiar nad Hronom", "okres": "Žiar nad Hronom"})
        self.assertEqual((rows[1]["name"], rows[1]["street"]), ("Produkčné hospodárstvo & predaj z dvora", ""))

    def test_a_company_without_establishments_gives_nothing(self):
        self.assertEqual(fr.establishments("<main>Žiadne záznamy neboli nájdené.</main>"), [])

    def test_the_last_visit_is_the_newest_date(self):
        self.assertEqual(fr.last_visit(VISITS), "2026-12-15")
        self.assertEqual(fr.last_visit("<main>Žiadne záznamy neboli nájdené.</main> 2026-01-01"), "")

    def test_the_monthly_list_keeps_companies_and_forgets_the_results(self):
        row = fr.month(MONTH)[0]
        self.assertEqual((row["pid"], row["name"], row["ico"], row["date"]), ("93128547", "Automat na mlieko", "00210447", "2026-12-15"))
        self.assertNotIn("vysledok", row)


class WhatSells(unittest.TestCase):
    def test_vending_machines(self):
        for name in ("Automat na mlieko", "Mliečny automat na SKM", "prevádzka mliečneho automatu", "Automat", "Mliekomat Senica"):
            self.assertEqual(fr.sells(name), "vending", name)

    def test_shops_and_sale_from_the_yard(self):
        for name in ("výroba a predaj", "Produkčné hospodárstvo + predaj z dvora", "Predajňa mliečnych výrobkov Lovčica Trubín",
                     "Hýrošova špajza", "Podniková predajňa mäsa", "Stánok Farmárske výrobky", "Vinotéka"):
            self.assertEqual(fr.sells(name), "shop", name)

    def test_what_is_not_for_shoppers(self):
        for name in ("Produkčné hospodárstvo", "Pestovateľ", "Poľovnícke združenie", "Výdojové hospodárstvo", "Závodná jedáleň", "Sklad obilia",
                     "Predaj krmív", "Kávový automat", "Veľkoobchodný sklad", "Pohostinstvo a predajňa"):
            self.assertEqual(fr.sells(name), "", name)

    def test_vans_fairs_and_e_shops_have_no_place_on_a_map(self):
        for name in ("Pojazdná predajňa TN 554 DA", "Mobilná predajňa RK 767 YD", "Ambulantný predaj", "Ambulatný predaj pekárenských výrobkov", "Ambulaný predaj",
                     "Internetový predaj", "internetový predaj", "stánok - jarmok", "Predajný stánok -TRHY", "Farmárske trhy - predajný stánok", "Predaj z auta PP337CT",
                     "Príležitostný predajný stánok", "Predaj MÚ počas HA", "Predaj burčiaku Modranské vinobranie", "Stánok s burčiakom"):
            self.assertEqual(fr.sells(name), "", name)

    def test_a_machine_stays_a_machine_whatever_licence_it_has(self):
        for name in ("Ambulantný predaj - mliečny automat", "Mobilný mliečny automat", "Mobilný automat na predaj surového kravského mlieka"):
            self.assertEqual(fr.sells(name), "vending", name)


class FitsTheMap(unittest.TestCase):
    BUTCHER = "Spracovanie mäsových a hydinových mäsových výrobkov"

    def test_shops_of_farms_dairies_and_wineries_fit(self):
        for nace, company in (("Chov dojníc", "MVL AGRO, s.r.o."), ("Výroba mliečnych výrobkov", "SYREX, s. r. o."), ("Výroba hroznového vína", "TAJNA s. r. o.")):
            self.assertTrue(fr.fits(nace, company, "Predajňa"), company)

    def test_ordinary_butchers_stay_out_like_those_in_openstreetmap(self):
        self.assertFalse(fr.fits(self.BUTCHER, "TAURIS, a.s.", "Predajňa mäsa"))
        self.assertFalse(fr.fits("Spracovanie čaju a kávy", "Goriffee s. r. o.", "Predajný automat-balená pražená káva"))

    def test_a_farm_or_a_dairy_that_entered_meat_as_its_main_trade_fits(self):
        self.assertTrue(fr.fits(self.BUTCHER, "AGROFARMA Brvnište, s. r. o.", "Predajňa mäso údeniny"))
        self.assertTrue(fr.fits(self.BUTCHER, "MILKY s.r.o.", "Predajný stánok"))
        self.assertTrue(fr.fits("Maloobchod s pohonnými hmotami", "SLOVAL INVEST a.s.", "Predaj malého množstva vajec"))

    def test_private_persons_are_never_listed(self):
        for name in ("Roľnícke družstvo Vzor", "AGRO s. r. o.", "Farma, spol. s r.o.", "PD Vzor a.s.", "Vzor, s.r.o. - v konkurze", "PPD Vzor, družstvo"):
            self.assertTrue(fr.is_company(name), name)
        for name in ("Ján Vzor", "Ján Vzor - SHR", "Mgr. Jana Vzorová", "Ján Vzor VČELA", ""):
            self.assertFalse(fr.is_company(name), name)


class Companies(unittest.TestCase):
    def row(self, **change):
        return {"source": "rpo", "ico": "00210447", "name": "Poľnohospodárske družstvo Lovčica", "nace": "Zmiešané hospodárstvo",
                "is_person": "False", "consumer_relevant": "True", **change}

    def test_farms_and_cooperatives_are_looked_up(self):
        self.assertTrue(fr.worth_asking(self.row()))
        self.assertTrue(fr.worth_asking(self.row(name="AGRO s.r.o.", nace="Chov dojníc")))
        self.assertTrue(fr.worth_asking(self.row(name="Bio s.r.o.", nace="", source="organic_eu")))

    def test_private_persons_and_other_companies_are_not(self):
        self.assertFalse(fr.worth_asking(self.row(is_person="True")))
        self.assertFalse(fr.worth_asking(self.row(name="Stavby s.r.o.", nace="Výstavba obytných a neobytných budov")))
        self.assertFalse(fr.worth_asking(self.row(name="Bytové družstvo Nitra", nace="Prenájom a prevádzkovanie vlastných alebo prenajatých nehnuteľností")))
        self.assertFalse(fr.worth_asking(self.row(ico="")))

    def test_grain_farms_sell_to_mills_unless_they_are_a_cooperative(self):
        grain = "Pestovanie obilnín okrem ryže, strukovín a olejnatých semien"
        self.assertFalse(fr.worth_asking(self.row(name="AGRO s.r.o.", nace=grain)))
        self.assertTrue(fr.worth_asking(self.row(name="Roľnícke družstvo Horná Ves", nace=grain)))


class Renewal(unittest.TestCase):
    """Once a month: the newest inspections of the places we show."""

    ADDED = """id,source,name,seen,source_url,note
svps-93128547,svps,PD Lovčica,2026-03-01,https://svps.sk/prevadzky-za-subjekt/?ico=00210447,automat
svps-404,svps,Zrušený automat,2023-02-02,https://svps.sk/prevadzky-za-subjekt/?ico=00210447,"kedysi, dávno"
web-vzor,web,Farma Vzor,,https://farma.example/,
"""
    CHECKS = """id,name,status,source,seen,pid
osm-n1,Mliekomat,registered,https://svps.sk/prevadzky-za-subjekt/?ico=00210447,2026-12-20,11
osm-n2,Farma,sells,https://farma.example/,,
"""

    def renew(self, answer):
        """Ask a made-up register; returns the two lists afterwards and what was said."""
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as said:
            root = Path(folder)
            (root / "data/checks").mkdir(parents=True)
            for name, text in (("added_places", self.ADDED), ("places_checks", self.CHECKS)):
                (root / f"data/checks/{name}.csv").write_text(text, encoding="utf-8")
            with mock.patch.object(fr, "ROOT", root), mock.patch.object(fr, "PAUSE", 0), mock.patch.object(fr, "get", answer):
                fr.renew()
            return [(root / f"data/checks/{name}.csv").read_text(encoding="utf-8") for name in ("added_places", "places_checks")], said.getvalue()

    def test_newer_inspections_go_into_the_lists_and_nothing_else_changes(self):
        """The older date of the two stays when the register has nothing newer."""
        (added, checked), _ = self.renew(lambda page: COMPANY if "subjekt" in page else VISITS)
        self.assertEqual(added, self.ADDED.replace("2026-03-01", "2026-12-15"))
        self.assertEqual(checked, self.CHECKS)

    def test_a_place_the_register_no_longer_has_is_named(self):
        """Somebody has to look whether it closed; the map does not change by itself."""
        _, said = self.renew(lambda page: COMPANY if "subjekt" in page else VISITS)
        self.assertRegex(said, r"(?m)^! .*Zrušený automat")
        self.assertNotIn("PD Lovčica", said)

    def test_a_place_without_an_inspection_for_two_years_is_named(self):
        """The machine may be long gone although nobody told the register."""
        _, said = self.renew(lambda page: COMPANY.replace("93128547", "404") + COMPANY if "subjekt" in page else "<main></main>")
        self.assertRegex(said, r"(?m)^! .*2023-02-02.*Zrušený automat")

    def test_a_silent_register_changes_nothing(self):
        """The refresh goes on with the dates we have."""
        def silent(page):
            raise SystemExit("the register does not answer")
        (added, checked), said = self.renew(silent)
        self.assertEqual((added, checked), (self.ADDED, self.CHECKS))
        self.assertRegex(said, r"(?m)^! .*does not answer")


if __name__ == "__main__":
    unittest.main()
