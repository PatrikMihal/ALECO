"""Checks scripts/osm_meta.py: who last looked at a place, also when the answer from last month is out of date.

A made-up OpenStreetMap answers instead of the real one.
Run: python3 -m unittest discover tests
"""
import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import osm_meta  # noqa: E402

PERSON, ROBOT = 10, 99  # edit (changeset) numbers
HISTORY = {1: [(1, "2015-04-02", PERSON), (2, "2026-12-10", PERSON)],                                    # a person came back in December
           2: [(1, "2016-01-01", PERSON), (2, "2026-05-01", ROBOT), (3, "2026-11-30", PERSON), (4, "2026-12-01", ROBOT)],
           3: [(1, "2017-01-01", PERSON), (2, "2026-05-01", ROBOT)]}                                      # only a robot since 2017


def answer(path):
    """What the made-up OpenStreetMap says."""
    def element(i, v):
        number, day, edit = v
        return {"type": "node", "id": i, "version": number, "timestamp": f"{day}T10:00:00Z", "changeset": edit, "tags": {"shop": "farm"}}
    if m := re.match(r"nodes\.json\?nodes=(.*)", path):
        return {"elements": [element(int(i), HISTORY[int(i)][-1]) for i in m[1].split(",")]}
    if m := re.match(r"node/(\d+)/history\.json", path):
        return {"elements": [element(int(m[1]), v) for v in HISTORY[int(m[1])]]}
    if path.startswith("changesets.json"):
        return {"changesets": [{"id": PERSON, "changes_count": 3, "tags": {}}, {"id": ROBOT, "changes_count": 9000, "tags": {"bot": "yes"}}]}
    return {"features": []}  # no notes


class LastPersonTest(unittest.TestCase):
    """The date on the card is the last time a person touched the place."""

    def dates(self, cache, *options):
        """Run the script on the three made-up places with last month's answers in the cache."""
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            root = Path(folder)
            (root / "site/data").mkdir(parents=True)
            (root / "site/data/places.geojson").write_text(json.dumps({"features": [
                {"properties": {"id": f"osm-n{i}", "source": "osm"}, "geometry": {"coordinates": [19, 48]}} for i in HISTORY]}))
            (root / "meta.json").write_text(json.dumps(cache))
            with mock.patch.multiple(osm_meta, ROOT=root, CACHE=root / "meta.json", get=answer), \
                    mock.patch.object(sys, "argv", ["osm_meta.py", *options]):
                osm_meta.main()
            return {i: c["human"][:10] for i, c in json.loads((root / "meta.json").read_text())["current"].items()}

    RIGHT = {"n1": "2026-12-10", "n2": "2026-11-30", "n3": "2017-01-01"}
    LAST_MONTH = {"current": {"n1": {"v": 1, "ts": "2015-04-02T10:00:00Z", "cs": PERSON, "human": "2015-04-02T10:00:00Z", "tags": {}},
                              "n2": {"v": 2, "ts": "2026-05-01T10:00:00Z", "cs": ROBOT, "human": "2016-01-01T10:00:00Z", "tags": {}}},
                  "history": {"n2": [{"v": 1, "ts": "2016-01-01T10:00:00Z", "cs": PERSON}, {"v": 2, "ts": "2026-05-01T10:00:00Z", "cs": ROBOT}]},
                  "changesets": {}}

    def test_a_first_run(self):
        """Nothing in the cache yet."""
        self.assertEqual(self.dates({}), self.RIGHT)

    def test_a_refresh_asks_again(self):
        """Last month's answers are replaced, also the history of a place that robots edit."""
        self.assertEqual(self.dates(self.LAST_MONTH, "--refresh"), self.RIGHT)


class PatienceTest(unittest.TestCase):
    """The OpenStreetMap server is sometimes busy for a moment (error 503 ended a whole refresh on 26 December 2026)."""

    def ask(self, *answers):
        """Ask once, while the server gives these answers one after another; returns the result and how often it was asked."""
        left = list(answers)

        def server(request, timeout):
            """An error is raised, anything else is the answer."""
            reply = left.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return io.BytesIO(json.dumps(reply).encode())

        with mock.patch("urllib.request.urlopen", server), mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            try:
                result = osm_meta.get("notes.json")
            except urllib.error.HTTPError as e:
                result = e.code
        return result, len(answers) - len(left)

    @staticmethod
    def error(code):
        """An error page."""
        return urllib.error.HTTPError("https://example.org", code, "", {}, None)

    def test_a_busy_server_is_asked_again(self):
        """Two errors and a cut connection, then the answer."""
        self.assertEqual(self.ask(self.error(503), TimeoutError(), self.error(429), {"ok": 1}), ({"ok": 1}, 4))

    def test_not_for_ever(self):
        """After the fourth error it gives up."""
        self.assertEqual(self.ask(*[self.error(503)] * 6), (503, 4))

    def test_a_deleted_place_is_an_answer(self):
        """Not found and gone are no reason to wait."""
        self.assertEqual(self.ask(self.error(410), {"ok": 1}), (410, 1))


if __name__ == "__main__":
    unittest.main()
