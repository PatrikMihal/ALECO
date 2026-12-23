"""Checks that the whole project gives ALECO's current address.

In December 2026 the GitHub account was renamed. The old address died, but the page still named it, so shared links lost
their picture and search engines were sent to a dead page. If the address changes again (for example to a domain of its
own), change SITE and REPO here first, run the tests, and correct every file they list.

Run: python3 -m unittest discover tests
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://patrikmihal.github.io/ALECO/"
REPO = "https://github.com/PatrikMihal/ALECO"


def read(path):
    """The text of one project file."""
    return (ROOT / path).read_text(encoding="utf-8")


def files_that_name_the_address():
    """The page, the documentation and the scripts: every file that may tell someone where ALECO lives."""
    scripts = [p.relative_to(ROOT).as_posix() for p in sorted((ROOT / "scripts").glob("*.*")) if p.suffix in (".py", ".sh")]
    return ["site/index.html", "site/app.js", "README.md", "PLAN.md", "DATA_INVENTORY.md", *scripts]


class AddressTest(unittest.TestCase):
    """People, search engines and link previews all get the current address."""

    def test_search_engines_are_sent_to_the_live_site(self):
        """The page's canonical link is the current address."""
        self.assertIn(f'<link rel="canonical" href="{SITE}">', read("site/index.html"))

    def test_link_previews_point_to_the_live_site(self):
        """LinkedIn, Facebook and WhatsApp read the address from og:url."""
        self.assertIn(f'<meta property="og:url" content="{SITE}">', read("site/index.html"))

    def test_link_previews_load_the_picture_from_the_live_site(self):
        """They load the picture from og:image, which must be a full address."""
        self.assertIn(f'<meta property="og:image" content="{SITE}og.png">', read("site/index.html"))

    def test_no_file_gives_another_address(self):
        """Any other owner in a github.io or github.com address of ALECO is listed with its file and line."""
        current = {SITE.removeprefix("https://").rstrip("/"), REPO.removeprefix("https://")}
        wrong = [f"{path}:{number} {address}"
                 for path in files_that_name_the_address()
                 for number, line in enumerate(read(path).splitlines(), 1)
                 for address in re.findall(r"[\w-]+\.github\.io/ALECO|github\.com/[\w-]+/ALECO", line)
                 if address not in current]
        self.assertEqual(wrong, [])


if __name__ == "__main__":
    unittest.main()
