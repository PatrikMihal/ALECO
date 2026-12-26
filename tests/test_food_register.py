"""Checks the reader of the public food register (scripts/food_register.py) on small copies of its pages.

Run: python3 -m unittest tests.test_food_register
"""
import sys
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
