"""House numbers and village points from the OSM extract for the certified producers' addresses.

Certificates give an address, but Nominatim only finds about a third of the houses, so most pins used to sit in the
village centre. The extract has 1.6 million Slovak house numbers. This goes through them and keeps, for every certified
producer on the map, the houses with the same number within 15 km, plus all named villages, hamlets and town parts
(GeoNames has some in the wrong place: Vyšné Valice was 22 km off). scripts/address_points.py picks the right one.

Input : the extract scripts/fetch_sources.py downloads, site/data/places.geojson (run build_seed.py first)
Output: data/raw/osm_addresses.json
Run   : uv run --no-project --with osmium==4.3.2 python scripts/osm_addresses.py      (about 80 s), then build_seed.py again
        (part of scripts/refresh.py)
        with two file names it does the same for addresses of our own, for example shops from the food register that are not on the
        map yet: osm_addresses.py new.json found.json, where new.json is [{"id", "address", "city", "at": [lat, lon] nearby}]
"""
import json
import math
import sys
import time
from pathlib import Path

import osmium

sys.path.insert(0, str(Path(__file__).parent))
from address_points import fold, parse, street  # noqa: E402
from osm_small import cut  # noqa: E402
from paths import PBF, ROOT  # noqa: E402

OUT = ROOT / "data/raw/osm_addresses.json"
KEYS = ("addr:housenumber", "addr:conscriptionnumber", "addr:streetnumber", "place", "highway")  # all that needed() looks at
PLACES = {"city", "town", "village", "hamlet", "suburb", "neighbourhood", "quarter", "isolated_dwelling", "locality"}


def dist(a, b):
    """Metres between two [lat, lon] points, good enough for short distances."""
    return math.hypot((a[1] - b[1]) * 111320 * math.cos(math.radians(a[0])), (a[0] - b[0]) * 110574)


def to_segment(p, a, b):
    """Metres from a point to a piece of road."""
    k = math.cos(math.radians(p[0])) * 111320
    ax, ay, bx, by, px, py = a[1] * k, a[0] * 110574, b[1] * k, b[0] * 110574, p[1] * k, p[0] * 110574
    sq = (bx - ax) ** 2 + (by - ay) ** 2
    t = max(0, min(1, ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / sq)) if sq else 0
    return math.hypot(px - ax - t * (bx - ax), py - ay - t * (by - ay))


def producers():
    """The certified producers on the map: where to look for their houses."""
    for f in json.loads((ROOT / "site/data/places.geojson").read_text())["features"]:
        p = f["properties"]
        if p["source"] == "traces" and p.get("address"):
            yield {"id": p["id"], "address": p["address"], "city": p.get("city", ""), "at": f["geometry"]["coordinates"][::-1]}


def main(source=None, out=None):
    """Find the candidate houses for every certified producer, or for the addresses in a file, and write them down."""
    want, numbers = {}, {}
    for p in json.loads(Path(source).read_text(encoding="utf-8")) if source else producers():
        s, a, b = parse(p["address"])
        w = {"address": p["address"], "city": p["city"], "at": p["at"], "names": {fold(p["city"]), s}, "num": [a, b], "c": []}
        want[p["id"]] = w
        for x in {a, b} - {""}:
            numbers.setdefault(x, []).append(p["id"])
    objs, places, roads, t0, n = [], [], {}, time.time(), 0
    streets = {parse(w["address"])[0] for w in want.values()} - {""}

    def house(tags):
        """The producers this house number may belong to, and the number as it is written: (ids, conscription, street, whole)."""
        hn = tags.get("addr:housenumber", "").lower().replace(" ", "")
        cn, sn = tags.get("addr:conscriptionnumber", "").lower(), tags.get("addr:streetnumber", "").lower()
        if "/" in hn:
            x, _, y = hn.partition("/")
            cn, sn = cn or x, sn or y
        return {i for k in (cn, sn, hn) if k for i in numbers.get(k, ())}, cn, sn, hn

    def needed(o):
        """Objects worth keeping from the big file: villages, the streets we look for and houses with a number we look for."""
        t = o.tags
        return (o.is_node() and t.get("place") in PLACES and "name" in t
                or o.is_way() and "highway" in t and "name" in t and street(t["name"]) in streets
                or not o.is_relation() and bool(house(t)[0]))

    def keep(tags, lat, lon):
        """Note a house for the producers it may belong to."""
        ids, cn, sn, hn = house(tags)
        if ids:
            objs.append((ids, [round(lat, 6), round(lon, 6), tags.get("addr:street", ""), cn, sn, hn,
                               tags.get("addr:city") or tags.get("addr:place") or ""]))

    with cut(PBF, KEYS, needed) as small:
        for o in osmium.FileProcessor(str(small)).with_locations():
            t = o.tags
            if o.is_node() and t.get("place") in PLACES and "name" in t:
                places.append([fold(t["name"]), round(o.location.lat, 6), round(o.location.lon, 6), t["place"]])
            pts = [(x.location.lat, x.location.lon) for x in o.nodes if x.location.valid()] if o.is_way() else []
            if pts and "highway" in t and "name" in t and street(t["name"]) in streets:
                roads.setdefault(street(t["name"]), []).extend(zip(pts, pts[1:]))
            if "addr:housenumber" in t or "addr:conscriptionnumber" in t or "addr:streetnumber" in t:
                n += 1
                if o.is_node():
                    keep(t, o.location.lat, o.location.lon)
                elif pts:
                    keep(t, sum(a for a, _ in pts) / len(pts), sum(b for _, b in pts) / len(pts))
    # look around today's pin and around every place that bears the town's or the settlement's name
    for w in want.values():
        w["centres"] = [w["at"]] + [[la, lo] for nm, la, lo, _ in places if nm and nm in w["names"]]
    for ids, h in objs:
        for i in ids:
            if any(dist(h, c) < 15_000 for c in want[i]["centres"]) and h not in want[i]["c"]:
                want[i]["c"].append(h)
    # many address points carry no street name: note how far each is from the street the certificate names
    for w in want.values():
        segs = roads.get(parse(w["address"])[0], [])
        for h in w["c"]:
            near = [to_segment(h, a, b) for a, b in segs if abs(a[0] - h[0]) < 0.03 and abs(a[1] - h[1]) < 0.04]
            h.append(round(min(near)) if near else None)
    names = {x for w in want.values() for x in w["names"]}
    Path(out or OUT).write_text(json.dumps({
        "want": {i: {"address": w["address"], "city": w["city"], "c": w["c"]} for i, w in want.items()},
        "places": [p for p in places if p[0] in names or any(p[0] in x.split() for x in names)],
        "settlements": sorted({p[0] for p in places if p[3] in ("city", "town", "village", "hamlet", "suburb")})},
        ensure_ascii=False))
    print(f"{n} houses with a number we look for in {time.time() - t0:.0f} s; {sum(1 for w in want.values() if w['c'])} of {len(want)} "
          f"addresses have candidates; {len(places)} named places")


if __name__ == "__main__":
    main(*sys.argv[1:3])
