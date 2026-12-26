"""Hand-check results for places on the map: data/checks/places_checks.csv (committed, curated by hand).

status values
  sells      checked: sells to people directly (farm shop, e-shop, markets, delivery, vending machine)
  wholesale  checked: only sells to processors, wholesalers or supermarkets -> taken off the map
  closed     checked: no longer operating -> taken off the map
  duplicate  same place as another entry (see note) -> taken off the map
  not_local  not local food: supplements, cosmetics, products from imported raw materials -> taken off the map
  chain      a retail chain, franchise shop or a big food company's outlet -> taken off the map
  unclear    looked, found nothing useful -> stays, with the "please verify" note
lat/lon/address move a pin that sits in the wrong place (take them from a source we may use: the seller, OSM).
`how` is shown on the site in Slovak ("Predajňa na farme, e-shop"). website, phone and hours (written as in OpenStreetMap:
"Tu,Fr 14:00-18:00; Sa 08:00-12:00") fill gaps in the data; for a place that sells they also replace what the map had, so take
them from the seller. A website replaces the old one always. "-" in website, phone or hours takes a wrong one away.
The product words in `how` ("mlieko, syry, vajcia") also decide what the place is listed under in "Čo chcete kúpiť?".
Any place on the map can be checked, OSM shops and markets too: `set` adds the row when the id is not in the file yet.

  python3 scripts/checks.py init            add rows for BIO places not in the file yet (keeps what is filled in)
  python3 scripts/checks.py set < x.jsonl   update rows: one JSON object per line with "id" and the fields to set
  python3 scripts/checks.py stats           counts by status
"""
import csv
import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "data/checks/places_checks.csv"
FIELDS = ["id", "name", "kraj", "okres", "obec", "category", "products", "status", "how", "website", "phone",
          "source", "checked", "note", "lat", "lon", "address", "hours"]
STATUSES = {"sells", "wholesale", "closed", "duplicate", "not_local", "chain", "unclear", ""}
# the part of OpenStreetMap's way of writing hours that site/hours.js reads
_DAYS = r"(?:Mo|Tu|We|Th|Fr|Sa|Su|PH)(?:[-,](?:Mo|Tu|We|Th|Fr|Sa|Su|PH))*"
_TIMES = r"\d\d:\d\d-\d\d:\d\d(?:,\d\d:\d\d-\d\d:\d\d)*"
_MONTHS = r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?:-(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))?:? )?"
HOURS = re.compile(rf"24/7|{_MONTHS}{_DAYS} (?:{_TIMES}|off)(?:; {_MONTHS}{_DAYS} (?:{_TIMES}|off))*")
KRAJ_ORDER = ["Bratislavský", "Trnavský", "Trenčiansky", "Nitriansky", "Žilinský", "Banskobystrický", "Prešovský",
              "Košický"]


def load():
    """All rows by the place's id."""
    if not PATH.exists():
        return {}
    with open(PATH, encoding="utf-8") as f:
        return {r["id"]: {k: "" for k in FIELDS} | r for r in csv.DictReader(f)}


def save(rows):
    """Write the file, ordered by region, district and name."""
    PATH.parent.mkdir(parents=True, exist_ok=True)
    order = sorted(rows.values(), key=lambda r: (KRAJ_ORDER.index(r["kraj"]) if r["kraj"] in KRAJ_ORDER else 9,
                                                 r["okres"], r["name"]))
    with open(PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(order)


def init():
    """A row for every certified place that has none yet."""
    rows = load()
    places = json.loads((ROOT / "site/data/places.geojson").read_text())["features"]
    added = 0
    for feat in places:
        p = feat["properties"]
        if not p.get("bio") or p["id"] in rows:
            continue
        rows[p["id"]] = {k: "" for k in FIELDS} | {
            "id": p["id"], "name": p["name"], "kraj": p.get("kraj", ""), "okres": p.get("okres", ""),
            "obec": p.get("obec", ""), "category": p.get("label") or p["category"],
            "products": (p.get("products") or "")[:160]}
        added += 1
    save(rows)
    print(f"{len(rows)} rows, {added} added")


def set_rows():
    """Record decisions: one JSON object per line."""
    rows = load()
    places = None
    n = 0
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        upd = json.loads(line)
        rid = upd.pop("id")
        if rid not in rows:
            # any place on the map can be checked, OSM shops and markets too: add its row first
            places = places or {f["properties"]["id"]: f["properties"]
                                for f in json.loads((ROOT / "site/data/places.geojson").read_text())["features"]}
            p = places.get(rid)
            if not p:
                sys.exit(f"unknown id {rid}")
            rows[rid] = {k: "" for k in FIELDS} | {
                "id": rid, "name": p["name"], "kraj": p.get("kraj", ""), "okres": p.get("okres", ""),
                "obec": p.get("obec", ""), "category": p.get("label") or p["category"],
                "products": (p.get("products") or "")[:160]}
        if upd.get("status", "") not in STATUSES:
            sys.exit(f"bad status {upd['status']} for {rid}")
        if upd.get("hours", "-") not in ("", "-") and not HOURS.fullmatch(upd["hours"]):
            sys.exit(f"bad hours {upd['hours']} for {rid}; write them like Mo-Fr 08:00-16:00; Sa 08:00-12:00")
        rows[rid].update({k: str(v) for k, v in upd.items() if k in FIELDS})
        rows[rid]["checked"] = date.today().isoformat()
        n += 1
    save(rows)
    print(f"updated {n}")


def stats():
    """How many places have which status."""
    rows = load()
    by = {}
    for r in rows.values():
        by.setdefault(r["status"] or "not checked yet", []).append(r)
    for k, v in sorted(by.items(), key=lambda kv: -len(kv[1])):
        print(f"{k}: {len(v)}")


if __name__ == "__main__":
    {"init": init, "set": set_rows, "stats": stats}[sys.argv[1]]()
