"""Refresh everything on the map with one command.

  python3 scripts/refresh.py             download the newest sources, rebuild the map and the pages, compare with the old map, run the tests
  python3 scripts/refresh.py --offline   only rebuild from what is already here (after changing a rule or a check)
  python3 scripts/refresh.py --accept    publish the new data although it differs a lot (after you looked at why)

If a step fails or the new data looks wrong (see problems()), the old public files are put back and the new ones are kept in
data/out/refused for a look. Nothing goes online by itself: commit and run scripts/deploy.sh afterwards. What changed is
written to data/out/refresh.md. A full run takes about five minutes.

Links to a place that got a new number in OpenStreetMap (shared links, printed signs) keep working: moved() finds where it
went and site/data/moved.json tells the page.
"""
import collections
import json
import math
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from admin import fold  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ("site/data", "data/checks", "site/okres", "site/produkt", "site/sitemap.xml")  # what a run may change and what is put back when it goes wrong
MOVED = "site/data/moved.json"  # {old id: new id}, read by site/app.js when a link leads to a place the map does not know
OSMIUM, PYPDF = "osmium==4.3.2", "pypdf==7.4.0"
DETAILS = {"phone": "phone numbers", "hours": "opening hours", "website": "websites", "products": "product lists", "buy": "places with known products"}


def script(name, *options, package=""):
    """The command that runs one of our scripts, with a package when it needs one."""
    python = ["uv", "run", "-q", "--no-project", "--with", package, "python"] if package else [sys.executable]
    return [*python, f"scripts/{name}.py", *options]


def stages(offline):
    """The steps in order; steps in the same stage do not depend on each other and run side by side."""
    build, tests = [script("build_seed")], [[sys.executable, "-m", "unittest", "discover", "tests"]]
    map_files = ["uv", "run", "-q", "--no-project", "--with", OSMIUM, "python", "-m", "unittest", "tests.test_osm_files"]
    pages = [script("build_pages")]
    if offline:
        return [[script("build_inventory")], build, pages, tests]
    return [[script("fetch_sources", "--force"), script("traces_organic"), map_files],
            [script("osm_extract", package=OSMIUM)],
            [script("build_inventory")],
            [script("traces_details", "--download-only")],
            [script("traces_details", "--parse-only", package=PYPDF)],
            build,
            [script("osm_meta", "--refresh", "--notes"), script("osm_addresses", package=OSMIUM)],
            build,
            [script("checks", "init")],  # rows for newly certified places
            [script("check_websites"), script("food_register", "renew")],
            build,
            pages,
            tests]


def features(root):
    """The places the site shows now, with their positions."""
    return json.loads((root / "site/data/places.geojson").read_text(encoding="utf-8"))["features"]


def load(root):
    """The places the site shows now, without their positions."""
    return [f["properties"] for f in features(root)]


def metres(a, b):
    """The distance of two places, good enough within a village."""
    (lon1, lat1), (lon2, lat2) = a["geometry"]["coordinates"], b["geometry"]["coordinates"]
    return math.hypot((lon2 - lon1) * 111320 * math.cos(math.radians(lat1)), (lat2 - lat1) * 111320)


def moved(old, new, earlier):
    """Where links to vanished places lead now: {old id: new id}, together with the moves of earlier refreshes.

    A mapper who redraws a shop gives it a new number. The nearest place of the same name within 300 metres is taken for it."""
    here, same_name = {f["properties"]["id"] for f in new}, collections.defaultdict(list)
    for f in new:
        same_name[fold(f["properties"]["name"])].append(f)
    found = {}
    for f in old:
        p = f["properties"]
        near = [(metres(f, g), g["properties"]["id"]) for g in same_name[fold(p["name"])]] if p["name"] and p["id"] not in here else []
        if near and min(near)[0] <= 300:
            found[p["id"]] = min(near)[1]
    every = {**{a: found.get(b, b) for a, b in earlier.items()}, **found}
    return {a: b for a, b in sorted(every.items()) if b in here and a not in here}


def count(places, field):
    """How many places have this detail."""
    return sum(1 for p in places if p.get(field))


def problems(old, new):
    """Reasons not to publish the new data. In a normal month there are none."""
    found, ids = [], {p["id"] for p in new}
    if abs(len(new) - len(old)) > 0.05 * len(old):
        found.append(f"{len(new)} places instead of {len(old)}")
    if abs(count(new, "bio") - count(old, "bio")) > 0.15 * count(old, "bio"):
        found.append(f"{count(new, 'bio')} organic badges instead of {count(old, 'bio')}")
    for field, name in DETAILS.items():
        if count(new, field) < 0.85 * count(old, field):
            found.append(f"{count(new, field)} {name} instead of {count(old, field)}")
    found += [f"a verified place is gone: {p['name']} ({p['id']})" for p in old if p.get("checked") and p["id"] not in ids]
    before, after = (collections.Counter(p["okres"] for p in places) for places in (old, new))
    found += [f"{after[d]} places in the {d} district instead of {n}" for d, n in before.items() if n >= 5 and after[d] < 0.6 * n]
    return found


def report(old, new):
    """What changed, as text for data/out/refresh.md."""
    before, after = {p["id"]: p for p in old}, {p["id"]: p for p in new}
    lines = [f"# Refresh of {time.strftime('%Y-%m-%d %H:%M')}", "", "| | Before | After |", "|---|---:|---:|", f"| Places | {len(old)} | {len(new)} |",
             f"| Organic badges | {count(old, 'bio')} | {count(new, 'bio')} |", f"| Verified | {count(old, 'checked')} | {count(new, 'checked')} |"]
    lines += [f"| {name.capitalize()} | {count(old, field)} | {count(new, field)} |" for field, name in DETAILS.items()]
    for title, ids, source in (("New", after.keys() - before.keys(), after), ("Gone", before.keys() - after.keys(), before)):
        lines += ["", f"## {title}: {len(ids)}", ""]
        lines += sorted(f"- {source[i]['name']}, {source[i].get('obec', '')} ({source[i]['category']}, {i})" for i in ids)
    badge = [i for i in after.keys() & before.keys() if bool(after[i].get("bio")) != bool(before[i].get("bio"))]
    lines += ["", f"## Badge changed: {len(badge)}", ""] + sorted(f"- {after[i]['name']}: {'now organic' if after[i].get('bio') else 'no longer'} ({i})" for i in badge)
    return "\n".join(lines) + "\n"


def step(command, root):
    """Run one command; returns (worked, its output). Lines that start with "!" are for a person and are shown."""
    started = time.time()
    done = subprocess.run(command, cwd=root, capture_output=True, text=True)
    name = " ".join(c for c in command if c.startswith("scripts/") or c.startswith("--") and c not in ("--no-project", "--with")) or command[-1][:60]
    print("\n".join([f"{'ok    ' if done.returncode == 0 else 'FAILED'} {name} ({time.time() - started:.0f} s)",
                     *(line for line in done.stdout.splitlines() if line.startswith("!"))]), flush=True)
    return done.returncode == 0, done.stdout + done.stderr


def copy(source, target):
    """Make the public files in one place the same as in another. Only files that differ are written, because iCloud turns files that
    are deleted and written again at once into copies ("places 2.csv")."""
    for d in PUBLIC:
        wanted = {f.relative_to(source) for f in [source / d, *(source / d).rglob("*")] if f.is_file()}
        if not wanted:
            continue
        for f in wanted:
            if not (target / f).exists() or (target / f).read_bytes() != (source / f).read_bytes():
                (target / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source / f, target / f)
        for f in sorted((target / d).rglob("*"), reverse=True):  # the deepest first, so that emptied folders go too
            if f.is_file() and f.relative_to(target) not in wanted:
                f.unlink()
            elif f.is_dir() and not any(f.iterdir()):
                f.rmdir()


def run(todo, root=ROOT, accept=False):
    """Run the stages; keep the new public files only when every step worked and the result looks right."""
    kept, refused = root / "data/out/before-refresh", root / "data/out/refused"

    def put_back(why):
        """Undo: keep the new files for a look and show the old ones again."""
        copy(root, refused)
        try:
            odd = problems(old, load(root))
        except (OSError, ValueError, KeyError):  # a step broke off in the middle of writing
            odd = []
        copy(kept, root)
        print("\nSTOPPED. The old data is back in place, the new data is in data/out/refused.\n" + why, flush=True)
        if odd:
            print("The new data looks wrong:\n" + "\n".join(f"- {w}" for w in odd)
                  + "\nIf this is right after all, run again with --accept.", flush=True)
        return False

    before = features(root)
    old = [f["properties"] for f in before]
    copy(root, kept)
    for stage in todo:
        with ThreadPoolExecutor(len(stage)) as pool:
            results = list(pool.map(lambda c: step(c, root), stage))
        for worked, said in results:
            if not worked:
                return put_back("The step said:\n" + said[-3000:])
    new = load(root)
    wrong = problems(old, new)
    if wrong and not accept:
        return put_back("Every step worked, but the result differs too much from the map of last time.")
    links = root / MOVED
    links.write_text(json.dumps(moved(before, features(root), json.loads(links.read_text(encoding="utf-8")) if links.exists() else {}), indent=0) + "\n", encoding="utf-8")
    text = report(old, new)
    (root / "data/out/refresh.md").write_text(text, encoding="utf-8")
    print("\n" + text.split("\n## ")[0] + ("\nAccepted although: " + "; ".join(wrong) if wrong else "") + "\nDetails: data/out/refresh.md", flush=True)
    return True


if __name__ == "__main__":
    sys.exit(0 if run(stages("--offline" in sys.argv), accept="--accept" in sys.argv) else 1)
