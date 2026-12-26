"""Checks scripts/osm_extract.py and scripts/osm_addresses.py on a tiny made-up OpenStreetMap file.

They need the osmium package, so the plain test run skips them; scripts/refresh.py runs them with it:
uv run --no-project --with osmium==4.3.2 python -m unittest tests.test_osm_files
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import osmium
except ImportError:
    osmium = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


def tags(**kv):
    """Tags as XML; two underscores stand for a colon."""
    return "".join(f'<tag k="{k.replace("__", ":")}" v="{v}"/>' for k, v in kv.items())


def node(i, lat, lon, **kv):
    """A point."""
    return f'<node id="{i}" version="3" timestamp="2024-05-06T07:08:09Z" lat="{lat}" lon="{lon}">{tags(**kv)}</node>'


def way(i, points, **kv):
    """A line or an area."""
    return f'<way id="{i}" version="1" timestamp="2020-01-02T03:04:05Z">{"".join(f"<nd ref={chr(34)}{p}{chr(34)}/>" for p in points)}{tags(**kv)}</way>'


OSM = "\n".join(["<osm version='0.6'>",
    node(1, 48.0, 18.0), node(2, 48.0, 18.4), node(3, 48.4, 18.4), node(4, 48.4, 18.0),                      # corners of the municipality
    node(10, 48.1, 18.1, shop="bakery", name="Pekáreň"), node(11, 48.1, 18.2, shop="shoes", name="Obuv"),
    node(12, 48.2, 18.2, amenity="restaurant", name="Salaš Vzor"), node(13, 48.2, 18.2, amenity="restaurant", name="Pizzeria"),
    node(20, 48.30, 18.30), node(21, 48.30, 18.31), node(22, 48.31, 18.31),                                  # corners of the farm shop
    node(30, 48.150, 18.150, place="village", name="Vzorová"), node(31, 48.151, 18.151, addr__housenumber="12/5"),
    node(32, 48.152, 18.152, addr__housenumber="99"), node(33, 48.1512, 18.1500), node(34, 48.1512, 18.1520),
    way(40, [1, 2, 3], boundary="administrative"), way(41, [3, 4, 1]),
    way(50, [20, 21, 22, 20], shop="farm", name="Farma"), way(51, [20, 21, 22, 20], building="yes"),
    way(60, [33, 34], highway="residential", name="Lesná"), way(61, [33, 34], highway="residential", name="Iná"),
    '<relation id="70" version="1" timestamp="2020-01-02T03:04:05Z"><member type="way" ref="40" role="outer"/><member type="way" ref="41" role="outer"/>'
    + tags(type="boundary", boundary="administrative", admin_level="8", name="Vzorová") + "</relation>", "</osm>"])


@unittest.skipUnless(osmium, "needs the osmium package")
class OsmTest(unittest.TestCase):
    """From the map file to our own small files."""

    def run_script(self, name, osm=OSM, borders=None):
        """Run one of the two scripts on the made-up map; returns what it wrote. borders are the ones from the previous run."""
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            root = Path(folder)
            for d in ("data/raw/osm", "site/data"):
                (root / d).mkdir(parents=True)
            (root / "map.osm").write_text(osm, encoding="utf-8")
            if borders is not None:
                (root / "data/raw/osm/admin_sk.json").write_text(json.dumps(borders), encoding="utf-8")
            (root / "site/data/places.geojson").write_text(json.dumps({"features": [{"geometry": {"coordinates": [18.15, 48.15]}, "properties": {
                "id": "bio-1", "source": "traces", "address": "Lesná 12/5", "city": "Vzorová"}}]}))
            script = __import__(name)
            with mock.patch.multiple(script, ROOT=root, PBF=root / "map.osm", **({"OUT": root / "data/raw/osm_addresses.json"} if name == "osm_addresses" else {})):
                script.main()
            return {p.name: json.loads(p.read_text(encoding="utf-8")) for p in (root / "data/raw").rglob("*.json")}

    def test_places_and_municipalities(self):
        """The bakery, the salaš and the farm shop with its middle point; the municipality as an area put together from two lines."""
        out = self.run_script("osm_extract")
        places = {f"{e['type'][0]}{e['id']}": e for e in out["osm_sk.json"]["elements"]}
        self.assertEqual(set(places), {"n10", "n12", "w50"})
        self.assertEqual((places["n10"]["lat"], places["n10"]["lon"], places["n10"]["version"], places["n10"]["timestamp"]), (48.1, 18.1, 3, "2024-05-06"))
        self.assertEqual(places["w50"]["center"], {"lat": 48.305, "lon": 18.305})
        [area] = out["admin_sk.json"]
        self.assertEqual((area["name"], area["level"], area["osm"], area["bbox"]), ("Vzorová", "8", "r70", [18.0, 48.0, 18.4, 48.4]))
        self.assertEqual({tuple(p) for p in area["rings"][0]}, {(18.0, 48.0), (18.4, 48.0), (18.4, 48.4), (18.0, 48.4)})

    def test_a_broken_border_keeps_its_previous_shape(self):
        """On 25 December 2026 an edit broke the border river Ipeľ, and the whole Nitra region was gone from the new file."""
        old = self.run_script("osm_extract")["admin_sk.json"]
        gap = OSM.replace(way(41, [3, 4, 1]), way(41, [3, 4]))
        self.assertEqual(self.run_script("osm_extract", gap)["admin_sk.json"], [])
        self.assertEqual(self.run_script("osm_extract", gap, old)["admin_sk.json"], old)

    def test_a_municipality_that_no_longer_exists_goes(self):
        """Merged villages must not stay for ever: only areas that are still in the file keep their old shape."""
        old = [dict(a, osm="r999", name="Zaniknutá") for a in self.run_script("osm_extract")["admin_sk.json"]]
        self.assertEqual([a["name"] for a in self.run_script("osm_extract", borders=old)["admin_sk.json"]], ["Vzorová"])

    def test_houses_of_certified_producers(self):
        """The house with the right number, how far it is from the street on the certificate, and the village point."""
        out = self.run_script("osm_addresses")["osm_addresses.json"]
        [house] = out["want"]["bio-1"]["c"]
        self.assertEqual(house[:2], [48.151, 18.151])
        self.assertIn("12", house[3:6])
        self.assertTrue(0 < house[-1] < 40, house)
        self.assertEqual(out["settlements"], ["vzorova"])

    def test_houses_for_a_list_of_addresses(self):
        """New places from another source, before they are on the map: the same search for the addresses in a file of our own."""
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            root = Path(folder)
            (root / "map.osm").write_text(OSM, encoding="utf-8")
            (root / "new.json").write_text(json.dumps([{"id": "svps-1", "address": "Lesná 99", "city": "Vzorová", "at": [48.15, 18.15]}]), encoding="utf-8")
            script = __import__("osm_addresses")
            with mock.patch.multiple(script, ROOT=root, PBF=root / "map.osm"):
                script.main(root / "new.json", root / "found.json")
            out = json.loads((root / "found.json").read_text(encoding="utf-8"))
        self.assertEqual([h[:2] for h in out["want"]["svps-1"]["c"]], [[48.152, 18.152]])


if __name__ == "__main__":
    unittest.main()
