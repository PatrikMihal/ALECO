"""Checks scripts/admin.py: in which municipality, district and region a point lies.

Run: python3 -m unittest discover tests
"""
import json
import math
import random
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from admin import Admin  # noqa: E402


def inside(x, y, ring):
    """The textbook way, edge by edge: slow, but easy to see that it is right."""
    odd = False
    for (xi, yi), (xj, yj) in zip(ring, ring[-1:] + ring[:-1]):
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            odd = not odd
    return odd


def wavy(cx, cy, r, points, waves=9):
    """A ring with a ragged edge, like a real border."""
    ring = [(cx + r * (1 + 0.2 * math.sin(waves * a)) * math.cos(a), cy + r * (1 + 0.2 * math.cos(waves * a)) * math.sin(a))
            for a in (2 * math.pi * i / points for i in range(points))]
    return [[round(x, 6), round(y, 6)] for x, y in [*ring, ring[0]]]


def area(level, name, *rings):
    """One entry of the border file."""
    xs, ys = [p[0] for r in rings for p in r], [p[1] for r in rings for p in r]
    return {"osm": "r1", "level": level, "name": name, "bbox": [min(xs), min(ys), max(xs), max(ys)], "rings": list(rings)}


class AdminTest(unittest.TestCase):
    """A made-up region with a hole, a district and a village."""

    @classmethod
    def setUpClass(cls):
        """Write the border file once."""
        cls.kraj, cls.hole, cls.obec = wavy(18.5, 48.3, 0.5, 4000), wavy(18.7, 48.4, 0.05, 300), wavy(18.4, 48.2, 0.04, 200)
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        path = Path(cls.folder.name) / "admin.json"
        path.write_text(json.dumps([area("4", "Nitriansky kraj", cls.kraj, cls.hole), area("6", "okres Levice", cls.kraj), area("8", "Vzorová", cls.obec)]))
        cls.admin = Admin(path)

    def test_names(self):
        """The middle of the village."""
        self.assertEqual(self.admin.lookup(18.4, 48.2), {"kraj": "Nitriansky", "kraj_id": "nr", "okres": "Levice", "obec": "Vzorová", "in_sk": True, "town": False})

    def test_outside_and_in_a_hole(self):
        """Budapest is not in Slovakia, and neither is the hole."""
        self.assertFalse(self.admin.lookup(19.04, 47.5)["in_sk"])
        self.assertFalse(self.admin.lookup(18.7, 48.4)["in_sk"])

    def test_the_same_answers_as_edge_by_edge(self):
        """Ten thousand random points, many of them close to the border."""
        rnd = random.Random(7)
        for _ in range(10_000):
            x, y = rnd.uniform(17.8, 19.2), rnd.uniform(47.6, 49.0)
            if rnd.random() < 0.5:
                bx, by = rnd.choice(self.kraj)
                x, y = round(bx + rnd.uniform(-1e-4, 1e-4), 5), round(by + rnd.uniform(-1e-4, 1e-4), 5)
            self.assertEqual(self.admin.lookup(x, y)["in_sk"], inside(x, y, self.kraj) != inside(x, y, self.hole), (x, y))

    def test_quick(self):
        """20,000 lookups in a border of 4,000 points; walking along the whole border every time takes ten seconds."""
        rnd, started = random.Random(3), time.process_time()
        for _ in range(20_000):
            self.admin.lookup(rnd.uniform(18.0, 19.0), rnd.uniform(47.8, 48.8))
        self.assertLess(time.process_time() - started, 2)


if __name__ == "__main__":
    unittest.main()
