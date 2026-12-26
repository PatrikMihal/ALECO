"""Checks scripts/check_websites.py: which addresses are tested.

Run: python3 -m unittest discover tests
"""
import json
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_websites  # noqa: E402


class AddressesTest(unittest.TestCase):
    """The list of websites to test."""

    def test_dead_and_moved_pages_are_tested_again(self):
        """The map no longer holds the address of a dead website or a page that is gone, so without this the old address
        would come back with the next refresh as if nothing had happened."""
        places = [{"website": "https://zije.example"}, {"web_dead": True}, {}]
        before = [{"url": "https://mrtvy.example/", "ok": "0", "reason": "domain does not exist"},
                  {"url": "https://zmazany.example/", "ok": "0", "reason": "domain does not exist"},
                  {"url": "https://stary.example/", "ok": "1", "reason": ""},
                  {"url": "https://presun.example/stare", "ok": "1", "reason": "page gone, home page works: use https://presun.example/"}]
        sources = '{"tags": {"website": "http://www.mrtvy.example", "url": "https://presun.example/stare"}}'
        self.assertEqual(check_websites.addresses(places, [{"website": "overeny.example"}, {"website": ""}, {"website": "-"}], before, sources),
                         ["https://mrtvy.example/", "https://overeny.example", "https://presun.example/stare", "https://zije.example"])


class NoAnswerTest(unittest.TestCase):
    """A website that drops our connection may still work for everybody else: in 2026 a whole hosting company did not answer us."""
    SILENT = {"url": "https://farma.example/", "ok": 0, "status": "", "final_url": "", "title": "", "reason": "EOF occurred", "checked": "x"}

    def ask(self, days_ago, title="Farma Vzor", reason="EOF occurred"):
        """The second look at a silent website, when the Internet Archive saw it so many days ago with this title."""
        stamp = f"{date.today() - timedelta(days=days_ago):%Y%m%d}101112" if days_ago is not None else ""

        def archive(url, *args, **kwargs):
            """Stands in for web.archive.org."""
            if "/cdx/" in url:
                return 200, url, json.dumps([["timestamp"], [stamp]] if stamp else [])
            return 200, url, f"<title>{title}</title><p>Predaj z dvora</p>"
        with mock.patch.object(check_websites, "fetch", side_effect=archive), mock.patch.object(check_websites, "curl_status", return_value=(0, "")):
            return check_websites.recheck({**self.SILENT, "reason": reason})

    def test_the_archive_saw_it_lately(self):
        """Then it counts as alive, and the reason says how we know."""
        res = self.ask(200)
        self.assertEqual((res["ok"], res["title"]), (1, "Farma Vzor"))
        self.assertIn(str(date.today() - timedelta(days=200)), res["reason"])

    def test_a_server_that_hangs_up_proves_nothing(self):
        """Without a recent copy we do not know, so the link stays and the card does not say that the place may have closed."""
        for days, words in ((900, str(date.today() - timedelta(days=900))), (None, "does not know it")):
            res = self.ask(days, reason="Remote end closed connection without response")
            self.assertEqual(res["ok"], 1)
            self.assertIn(words, res["reason"])

    def test_a_server_that_picks_up_and_says_nothing_proves_nothing_either(self):
        """The same hosting company, on another day: the line opens, but the encryption never starts."""
        self.assertEqual(self.ask(900, reason="_ssl.c:1126: The handshake operation timed out")["ok"], 1)

    def test_a_server_that_is_not_there_is_dead(self):
        """Nobody picks up at all, and the Internet Archive has not seen the website lately either."""
        self.assertEqual(self.ask(900, reason="timed out")["ok"], 0)
        self.assertEqual(self.ask(None, reason="[Errno 61] Connection refused")["ok"], 0)
        self.assertEqual(self.ask(100, reason="timed out")["ok"], 1)

    def test_the_archive_saw_a_casino(self):
        """Then the domain is lost, whether its server hangs up or not."""
        res = self.ask(100, title="Najlepšie online casino 2026")
        self.assertEqual((res["ok"], res["reason"]), (0, "parked or empty page"))

    def test_a_domain_that_does_not_exist_is_dead(self):
        """The archive is not asked: the domain is gone for everybody."""
        self.assertEqual(self.ask(10, reason="[Errno 8] nodename nor servname provided, or not known")["ok"], 0)


class MovedPageTest(unittest.TestCase):
    """A page is gone, but the website it belonged to may be fine."""

    def ask(self, home):
        """The second look at a page that is gone, when curl gets this answer from the home page."""
        gone = {"url": "https://obchod.example/miesto/kosice/", "ok": 0, "status": 404, "final_url": "", "title": "", "reason": "HTTP 404", "checked": "x"}
        with mock.patch.object(check_websites, "curl_status", side_effect=lambda url: (home if url == "https://obchod.example/" else 404, url)):
            return check_websites.recheck(gone)

    def test_the_home_page_takes_over(self):
        """The reason names the home page: build_seed.py puts it on the card."""
        self.assertEqual((self.ask(200)["ok"], self.ask(200)["reason"]), (1, "page gone, home page works: use https://obchod.example/"))

    def test_a_home_page_that_only_blocks_robots_works_too(self):
        """In December 2026 potravinynieotraviny.sk told our check 403 and counted as a dead website; people could open it."""
        for code in (401, 403, 429, 503):
            self.assertEqual(self.ask(code)["reason"], "page gone, home page works: use https://obchod.example/", code)

    def test_without_a_home_page_the_website_is_dead(self):
        """Then there is nothing left to link to."""
        for code in (0, 404, 410, 500):
            self.assertEqual(self.ask(code)["ok"], 0, code)


class SecondChanceTest(unittest.TestCase):
    """A website that was fine last time does not die because of one bad moment here."""

    def test_it_is_asked_once_more(self):
        """In December 2026 the computer fell asleep in the middle of a run, and four living websites counted as dead."""
        silent = {"url": "https://farma.example/", "ok": 0, "reason": "HTTP 404"}
        for answer, fine, ok, asked in ((1, {"https://farma.example/"}, 1, 1), (0, {"https://farma.example/"}, 0, 1), (1, set(), 0, 0)):
            with mock.patch.object(check_websites, "check", return_value={**silent, "ok": answer}) as check, \
                    mock.patch.object(check_websites, "recheck", side_effect=lambda res: res):
                self.assertEqual(check_websites.second_chance(silent, fine)["ok"], ok)
                self.assertEqual(check.call_count, asked)

    def test_a_living_website_is_left_alone(self):
        """Nobody asks it twice."""
        with mock.patch.object(check_websites, "check", side_effect=AssertionError):
            self.assertEqual(check_websites.second_chance({"url": "https://farma.example/", "ok": 1}, {"https://farma.example/"})["ok"], 1)


class RobotsTest(unittest.TestCase):
    """Servers that treat automatic visitors differently from people."""

    def test_a_bare_word_is_no_empty_website(self):
        """In December 2026 a dairy's server sent people its website and our check the word "OK", so the card said that the website no
        longer works. An empty page and an expired domain still count as dead."""
        for body, ok in (("OK\n", 1), ("", 0), ("<html><body></body></html>", 0), ("Domain has expired", 0)):
            with mock.patch.object(check_websites, "fetch", return_value=(200, "https://syraren.example/", body)):
                self.assertEqual(check_websites.check("https://syraren.example/")["ok"], ok, body)


class TakenOverTest(unittest.TestCase):
    """Websites that still answer, but no longer belong to the producer."""

    def test_casinos_and_empty_hosting_pages(self):
        """Seen on the map in December 2026: domains of a salaš, a bakery and a wine shop had been bought by casinos."""
        for title, text in [("Aké zahraničné online casino vybrať? Zoznam najlepších v SK", ""),
                            ("Kasyno bonus bez depozytu 2026 - darmowa kasa na start", ""),
                            ("Zahranicne kasina pre Slovakov 2026", ""),
                            ("Registrácia domén, hosting a servery :: Websupport.sk", ""),
                            ("www.vzor.sk", "www.vzor.sk Ez a domain a Rackhost-nál került regisztrálásra."),
                            ("Obchod bol už odstránený - Shoptet.sk", ""),
                            ("", "Na tejto doméne zatiaľ nič nie je")]:
            self.assertTrue(check_websites.lost(title, text), title)

    def test_the_words_of_a_page_come_without_its_styles_and_scripts(self):
        """The hosting company's page starts with 4,000 characters of styles, so its only sentence was never read."""
        page = ("<style>" + "h1 { margin: 0 } " * 400 + "</style><script>var a = '<b>1</b>';</script><!-- note -->"
                "<h1>www.vzor.sk</h1><p>Ez a domain a Rackhost-nál került regisztrálásra.</p>")
        self.assertEqual(check_websites.words(page), "www.vzor.sk Ez a domain a Rackhost-nál került regisztrálásra.")
        with mock.patch.object(check_websites, "fetch", return_value=(200, "http://www.vzor.sk/", f"<title>www.vzor.sk</title>{page}")):
            self.assertEqual(check_websites.check("http://www.vzor.sk/")["reason"], "parked or empty page")

    def test_producers_own_pages_are_fine(self):
        """A coming e-shop, a wine called Casino and a farm's own words stay."""
        for title, text in [("Vinárstvo Vzor", "Naše víno podávali aj v kasíne v Piešťanoch."),
                            ("Farma Vzor: predaj z dvora", "E-shop pripravujeme."),
                            ("Pekáreň Vzor", "Chlieb a pečivo")]:
            self.assertFalse(check_websites.lost(title, text), title)


if __name__ == "__main__":
    unittest.main()
