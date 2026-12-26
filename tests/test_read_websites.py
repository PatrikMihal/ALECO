"""Checks scripts/read_websites.py: which pages it reads, what it leaves alone, and that a claim must stand on the page.

A small local website answers instead of a real producer.
Run: python3 -m unittest discover tests
"""
import http.server
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import read_websites  # noqa: E402

PAGES = {
    "/": """<html><head><title>Farma Vzor</title><style>.x{}</style></head><body><nav><a href="/kontakt">Kontakt</a>
        <a href="/predaj-z-dvora/">Predaj z&nbsp;dvora</a> <a href="/tajne/predaj">Predaj</a> <a href="/galeria">Galéria</a>
        <a href="https://iny-web.sk/predaj">Predaj inde</a> <a href="/cennik.pdf">Cenník</a></nav>
        <script>var x = "predaj v skripte";</script><p>Vyrábame ovčí syr a bryndzu.</p></body></html>""",
    "/kontakt": "<title>Kontakt</title><p>Farma Vzor, Lesná 1</p><p>Tel.: 0900 123 456</p>",
    # many shop systems put a few hundred kilobytes of styles before the text
    "/predaj-z-dvora/": "<title>Predaj</title><style>" + ".x{color:red}" * 20000 + "</style><p>Predajňa na farme je otvorená v&nbsp;utorok a piatok od 14:00 do 18:00.</p>",
    "/galeria": "<title>Galéria</title><p>Fotky.</p>",
    "/tajne/predaj": "<title>Tajné</title><p>Toto roboty čítať nemajú.</p>",
    "/robots.txt": "User-agent: *\nDisallow: /tajne/\n",
}


class Site(http.server.BaseHTTPRequestHandler):
    """The made-up farm's website; remembers what was asked for."""
    asked = []

    def do_GET(self):  # noqa: N802  (the name http.server asks for)
        """Serve one of the pages above."""
        type(self).asked.append(self.path)
        body = PAGES.get(self.path, "").encode()
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/plain" if self.path.endswith(".txt") else "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        """Keep the test output clean."""


class ReadTest(unittest.TestCase):
    """Reading one producer's website."""

    @classmethod
    def setUpClass(cls):
        """Read the made-up site once."""
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.base = f"http://127.0.0.1:{server.server_port}"
        with mock.patch("time.sleep"):
            cls.pages = read_websites.read_site(cls.base + "/")

    def test_it_reads_the_pages_about_selling_and_contact(self):
        """And not the gallery, the price list as PDF or another company's website."""
        self.assertEqual({p["url"].removeprefix(self.base) for p in self.pages}, {"/", "/kontakt", "/predaj-z-dvora/"})

    def test_it_respects_robots_txt(self):
        """The forbidden page was not even asked for."""
        self.assertNotIn("/tajne/predaj", Site.asked)
        self.assertIn("/robots.txt", Site.asked)

    def test_text_is_what_a_visitor_reads(self):
        """No scripts or styles, and ordinary spaces."""
        text = "\n".join(p["text"] for p in self.pages)
        self.assertIn("Predajňa na farme je otvorená v utorok a piatok od 14:00 do 18:00.", text)
        self.assertNotIn("predaj v skripte", text)

    def test_shops_that_share_a_website_are_read_once(self):
        """Four shops of one bakery must not mean four visitors at the same moment."""
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(read_websites, "WEB", Path(folder)), mock.patch("time.sleep"):
            Site.asked.clear()
            shops = [{"id": f"osm-n{i}", "name": f"Predajňa {i}", "website": self.base + "/kontakt"} for i in range(4)]
            self.assertEqual(read_websites.save_all(shops), {"read": 4})
            self.assertEqual(Site.asked.count("/kontakt"), 1)
            self.assertEqual(json.loads((Path(folder) / "osm-n3.json").read_text())["name"], "Predajňa 3")

    def test_the_short_version_keeps_what_matters(self):
        """Selling, hours and the phone number stay."""
        short = read_websites.short(self.pages)
        for part in ("Predajňa na farme je otvorená", "0900 123 456", "ovčí syr"):
            self.assertIn(part, short)

    def test_a_quote_must_stand_on_the_page(self):
        """Word for word, apart from spaces and capitals."""
        ok = {"quote": "predajňa na farme  je otvorená v utorok", "phone": "+421 900 123 456"}
        self.assertEqual(read_websites.doubts(ok, self.pages), [])
        self.assertTrue(read_websites.doubts({**ok, "quote": "Predajňa je otvorená každý deň"}, self.pages))
        self.assertTrue(read_websites.doubts({**ok, "phone": "+421 900 123 457"}, self.pages))
        self.assertTrue(read_websites.doubts({"quote": ""}, self.pages))

    def test_opening_hours_must_stand_on_the_page_too(self):
        """Every time of day in the note, in any usual spelling."""
        page = [{"url": "x", "title": "", "text": "Predajňa: ut a pi 14:00 - 18:00, so 8.30 do 12 h. Tel. 0900 123 456"}]
        note = {"id": "1", "status": "sells", "quote": "ut a pi 14:00 - 18:00"}
        self.assertEqual(read_websites.doubts({**note, "hours": "Tu,Fr 14:00-18:00; Sa 08:30-12:00"}, page), [])
        self.assertEqual(read_websites.doubts({**note, "hours": "Tu,Fr 14:00-19:00"}, page), ["19:00 is not on the page"])

    def test_products_must_stand_on_the_page_too(self):
        """The map's product filter reads them from the note."""
        page = [{"url": "x", "title": "", "text": "Naše predajne: Vzorová 1. Pečieme voňavé rožky a pečivo."}]
        note = {"id": "1", "status": "sells", "quote": "Naše predajne: Vzorová 1."}
        self.assertEqual(read_websites.doubts({**note, "how": "Podniková predajňa: pečivo"}, page), [])
        self.assertEqual(read_websites.doubts({**note, "how": "Podniková predajňa: pečivo, vajcia"}, page), ["no word about vajcia on the page"])


if __name__ == "__main__":
    unittest.main()
