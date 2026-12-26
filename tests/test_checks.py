"""Checks scripts/checks.py: what may be written into the file with the hand checks.

Run: python3 -m unittest discover tests
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import checks  # noqa: E402


class SetTest(unittest.TestCase):
    """Recording decisions."""

    def setUp(self):
        """A project folder with one place on the map."""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        (root / "site/data").mkdir(parents=True)
        place = {"id": "osm-n1", "name": "Farma", "category": "farm", "obec": "Dedina", "okres": "Zvolen", "kraj": "Banskobystrický"}
        (root / "site/data/places.geojson").write_text(json.dumps({"features": [{"properties": place}]}), encoding="utf-8")
        for name, value in (("ROOT", root), ("PATH", root / "data/checks/places_checks.csv")):
            patch = mock.patch.object(checks, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def record(self, **note):
        """Send one decision as the command would get it."""
        with mock.patch("sys.stdin", io.StringIO(json.dumps({"id": "osm-n1", "status": "sells", **note}) + "\n")), \
                contextlib.redirect_stdout(io.StringIO()):
            checks.set_rows()
        return checks.load()["osm-n1"]

    def test_a_decision_is_kept_with_its_date(self):
        """The place gets its row, although nobody checked it before."""
        row = self.record(how="Predajňa na farme", hours="Mo-Fr 08:00-12:00,13:00-17:00; Sa 08:00-12:00")
        self.assertEqual((row["name"], row["how"], row["hours"]), ("Farma", "Predajňa na farme", "Mo-Fr 08:00-12:00,13:00-17:00; Sa 08:00-12:00"))
        self.assertRegex(row["checked"], r"^20\d\d-\d\d-\d\d$")

    def test_only_hours_the_page_can_read(self):
        """The same writing as in OpenStreetMap."""
        for good in ("24/7", "Mo-Su 06:00-22:00", "Tu,Fr 14:00-18:00", "Apr-Oct: Mo-Sa 09:00-17:00", "Mo-Fr 08:00-16:00; PH off"):
            self.record(hours=good)
        for bad in ("Po-Pi 8:00-16:00", "Mo-Fr 8-16", "denne", "Mo-Fr 08:00 - 16:00"):
            with self.assertRaises(SystemExit):
                self.record(hours=bad)

    def test_unknown_places_and_decisions_are_refused(self):
        """A typing error must not end up in the file."""
        for wrong in ({"id": "osm-n2"}, {"status": "ok"}):
            with self.assertRaises(SystemExit):
                self.record(**wrong)


if __name__ == "__main__":
    unittest.main()
