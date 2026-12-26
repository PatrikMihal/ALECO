"""Checks scripts/refresh.py: a normal month goes through, a broken download never replaces the data on the map.

Run: python3 -m unittest discover tests
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import refresh  # noqa: E402


def places(n=200, bio=40, phones=100, verified=3, district="Zvolen"):
    """A made-up map: n places, the first ones with a badge, a phone or a check."""
    return [{"id": f"osm-n{i}", "name": f"Farma {i}", "category": "farm", "okres": district if i % 2 else "Nitra", "bio": i < bio,
             **({"phone": "+421 900 000 000"} if i < phones else {}), **({"checked": "2026-12-01"} if i < verified else {})} for i in range(n)]


def write(root, items):
    """Put a made-up map where the site keeps its data."""
    (root / "site/data").mkdir(parents=True, exist_ok=True)
    (root / "site/data/places.geojson").write_text(json.dumps({"features": [{"properties": p, "geometry": {"coordinates": [18, 48]}} for p in items]}))


def read(root):
    """The ids the site would show."""
    return [f["properties"]["id"] for f in json.loads((root / "site/data/places.geojson").read_text())["features"]]


class StopTest(unittest.TestCase):
    """When the new data looks wrong."""

    def test_a_normal_month_goes_through(self):
        """Three places gone, five new, one new badge."""
        old = places()
        new = [p for p in places(205, bio=41) if p["id"] not in ("osm-n150", "osm-n151", "osm-n152")]
        self.assertEqual(refresh.problems(old, new), [])

    def test_many_missing_places_stop_it(self):
        """One in ten places gone means a broken download, not a bad month."""
        self.assertIn("180 places instead of 200", " ".join(refresh.problems(places(), places(180))))

    def test_many_new_places_stop_it_too(self):
        """A rule that stopped working lets everything in."""
        self.assertIn("230 places instead of 200", " ".join(refresh.problems(places(), places(230))))

    def test_missing_badges_stop_it(self):
        """The certificate list came back half empty."""
        self.assertIn("20 organic badges instead of 40", " ".join(refresh.problems(places(), places(bio=20))))

    def test_missing_phone_numbers_stop_it(self):
        """The places are there but their details are not."""
        self.assertIn("phone", " ".join(refresh.problems(places(), places(phones=50))))

    def test_a_verified_place_must_not_vanish_silently(self):
        """Its name is given, so that someone looks."""
        self.assertIn("Farma 1", " ".join(refresh.problems(places(), [p for p in places() if p["id"] != "osm-n1"])))

    def test_an_emptied_district_stops_it(self):
        """The total barely moves, but a whole district is gone."""
        old = places(400) + [dict(p, id=f"x{p['id']}", okres="Snina", bio=False) for p in places(10, bio=0, phones=0, verified=0)]
        self.assertIn("Snina", " ".join(refresh.problems(old, old[:402])))


class OrderTest(unittest.TestCase):
    """The steps come in the right order."""

    def test_the_pages_are_written_from_the_finished_data(self):
        """After the last build of the map and before the tests, which compare the two; the same when nothing is downloaded."""
        for offline in (False, True):
            names = [[" ".join(command) for command in stage] for stage in refresh.stages(offline)]
            at = {name: [i for i, stage in enumerate(names) if any(name in command for command in stage)] for name in ("build_seed", "build_pages", "discover")}
            self.assertEqual(len(at["build_pages"]), 1)
            self.assertLess(at["build_seed"][-1], at["build_pages"][0])
            self.assertLess(at["build_pages"][0], at["discover"][0])

    def test_the_food_register_is_asked_before_the_last_build(self):
        """Its new dates have to reach the map; without the internet nobody is asked."""
        names = [[" ".join(command) for command in stage] for stage in refresh.stages(offline=False)]
        asked = [i for i, stage in enumerate(names) if any("food_register.py renew" in command for command in stage)]
        built = [i for i, stage in enumerate(names) if any("build_seed" in command for command in stage)]
        self.assertEqual(len(asked), 1)
        self.assertLess(asked[0], built[-1])
        self.assertFalse(any("food_register" in " ".join(command) for stage in refresh.stages(offline=True) for command in stage))


class MovedTest(unittest.TestCase):
    """Links that people have shared or printed keep working when a mapper redraws a place and it gets a new number."""

    @staticmethod
    def at(place, name="Pekáreň Vzor", lon=18.0, lat=48.0):
        """A place on the map as it stands in the data."""
        return {"properties": {"id": place, "name": name}, "geometry": {"coordinates": [lon, lat]}}

    def test_the_same_place_under_a_new_number(self):
        """The same name, sixty metres on; capitals and accents do not matter."""
        self.assertEqual(refresh.moved([self.at("osm-w1")], [self.at("osm-n2", "PEKAREŇ VZOR", 18.0008)], {}), {"osm-w1": "osm-n2"})

    def test_another_shop_of_the_same_name_is_not_it(self):
        """Two kilometres on, or a different name next door."""
        self.assertEqual(refresh.moved([self.at("osm-w1")], [self.at("osm-n2", lon=18.03), self.at("osm-n3", "Iná pekáreň")], {}), {})

    def test_the_nearest_one_is_taken(self):
        """Two of the same name near by."""
        self.assertEqual(refresh.moved([self.at("osm-w1")], [self.at("osm-n2", lon=18.002), self.at("osm-n3", lon=18.0001)], {}), {"osm-w1": "osm-n3"})

    def test_older_moves_are_kept_and_followed(self):
        """w1 became n2 in spring and n2 becomes n3 now; w5 led to a place that has gone for good."""
        new = [self.at("osm-n3"), self.at("osm-n9", "Farma")]
        self.assertEqual(refresh.moved([self.at("osm-n2"), self.at("osm-n9", "Farma")], new, {"osm-w1": "osm-n2", "osm-w5": "osm-n6", "osm-w7": "osm-n9"}),
                         {"osm-w1": "osm-n3", "osm-n2": "osm-n3", "osm-w7": "osm-n9"})


class RunTest(unittest.TestCase):
    """What happens to the public files."""

    def run_steps(self, stages, **options):
        """Run made-up steps in a temporary project; returns whether it finished, the ids shown afterwards and the messages."""
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as said:
            root = Path(folder)
            write(root, places())
            stages = [[[sys.executable, "-c", code] for code in stage] for stage in stages]
            return refresh.run(stages, root, **options), read(root), said.getvalue()

    MAKE = "import json,pathlib; pathlib.Path('site/data/places.geojson').write_text(json.dumps({{'features': [{{'geometry': {{'coordinates': [18, 48]}}, 'properties': {{'id': f'osm-n{{i}}', " \
           "'name': f'Farma {{i}}', 'category': 'farm', 'okres': 'Zvolen' if i % 2 else 'Nitra', 'bio': i < 40, 'phone': '1' if i < 100 else '', " \
           "'checked': 'x' if i < 3 else ''}}}} for i in range({n})]}}))"

    def test_good_data_replaces_the_old(self):
        """201 places instead of 200."""
        done, shown, _ = self.run_steps([[self.MAKE.format(n=201)]])
        self.assertTrue(done)
        self.assertEqual(len(shown), 201)

    def test_what_a_person_should_look_at_is_shown(self):
        """A step marks such a line with an exclamation mark; everything else it says stays out of the way."""
        quiet = "pass; " * 12  # the message about a step starts with its first sixty characters
        _, _, said = self.run_steps([[quiet + "print('! the register no longer has: Automat Vzor'); print('321 asked')"]])
        self.assertIn("! the register no longer has: Automat Vzor", said)
        self.assertNotIn("321 asked", said)

    def test_odd_data_is_put_aside(self):
        """The old 200 places stay on the map."""
        done, shown, said = self.run_steps([[self.MAKE.format(n=120)]])
        self.assertFalse(done)
        self.assertEqual(len(shown), 200)
        self.assertIn("120 places instead of 200", said)

    def test_odd_data_can_be_accepted_after_a_look(self):
        """For the months when a rule changed on purpose."""
        done, shown, _ = self.run_steps([[self.MAKE.format(n=120)]], accept=True)
        self.assertTrue(done)
        self.assertEqual(len(shown), 120)

    def test_a_failed_step_puts_the_old_data_back(self):
        """The first step wrote new data, the second one broke, the third must not run."""
        done, shown, said = self.run_steps([[self.MAKE.format(n=199)], ["import sys; print('no connection'); sys.exit(3)"],
                                            ["open('ran-anyway', 'w')"]])
        self.assertFalse(done)
        self.assertEqual(len(shown), 200)
        self.assertIn("no connection", said)

    def test_pages_and_single_files_are_put_back_too(self):
        """The district pages and the site map belong to the data they were written from."""
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            root = Path(folder)
            write(root, places())
            (root / "site/okres/levice").mkdir(parents=True)
            old = {"site/okres/levice/index.html": "old page", "site/sitemap.xml": "old map"}
            for path, text in old.items():
                (root / path).write_text(text)
            broken = "import pathlib,sys; pathlib.Path('site/okres/levice/index.html').write_text('new'); pathlib.Path('site/sitemap.xml').write_text('new'); sys.exit(1)"
            self.assertFalse(refresh.run([[[sys.executable, "-c", broken]]], root))
            self.assertEqual({path: (root / path).read_text() for path in old}, old)

    def test_putting_back_touches_only_what_changed(self):
        """Files that are deleted and written again come back from iCloud as copies ("places 2.csv") beside the published ones."""
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            root = Path(folder)
            write(root, places())
            page, extra = root / "site/okres/zvolen/index.html", root / "site/okres/nitra/index.html"
            page.parent.mkdir(parents=True)
            page.write_text("Zvolen")
            on_disk = page.stat().st_ino  # a file that was deleted and written again gets a new number
            breaks = "import pathlib,sys; p = pathlib.Path('site/okres/nitra'); p.mkdir(); (p / 'index.html').write_text('new'); " \
                     "pathlib.Path('site/data/places.geojson').write_text('broken'); sys.exit('no')"
            self.assertFalse(refresh.run([[[sys.executable, "-c", breaks]]], root))
            self.assertEqual(page.stat().st_ino, on_disk)
            self.assertFalse(extra.exists())
            self.assertEqual(len(read(root)), 200)

    def test_a_failed_test_run_also_says_what_is_odd(self):
        """The last step is the tests; their output alone does not tell which places are missing."""
        done, _, said = self.run_steps([[self.MAKE.format(n=120)], ["import sys; print('FAILED (failures=1)'); sys.exit(1)"]])
        self.assertFalse(done)
        self.assertIn("120 places instead of 200", said)


if __name__ == "__main__":
    unittest.main()
