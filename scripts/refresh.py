"""Refresh everything on the map with one command.

  python3 scripts/refresh.py             download the newest sources, rebuild the map, compare it with the old one, run the tests
  python3 scripts/refresh.py --offline   only rebuild from what is already here (after changing a rule or a check)
  python3 scripts/refresh.py --accept    publish the new data although it differs a lot (after you looked at why)

If a step fails or the new data looks wrong (see problems()), the old public files are put back and the new ones are kept in
data/out/refused for a look. Nothing goes online by itself: commit and run scripts/deploy.sh afterwards. What changed is
written to data/out/refresh.md. A full run takes about five minutes.
"""
import collections
import json
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ("site/data", "data/checks")  # what a run may change and what is put back when it goes wrong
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
    if offline:
        return [[script("build_inventory")], build, tests]
    return [[script("fetch_sources", "--force"), script("traces_organic"), map_files],
            [script("osm_extract", package=OSMIUM)],
            [script("build_inventory")],
            [script("traces_details", "--download-only")],
            [script("traces_details", "--parse-only", package=PYPDF)],
            build,
            [script("osm_meta", "--refresh", "--notes"), script("osm_addresses", package=OSMIUM)],
            build,
            [script("checks", "init")],  # rows for newly certified places
            [script("check_websites")],
            build,
            tests]


def load(root):
    """The places the site shows now."""
    return [f["properties"] for f in json.loads((root / "site/data/places.geojson").read_text(encoding="utf-8"))["features"]]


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
    """Run one command; returns (worked, its output)."""
    started = time.time()
    done = subprocess.run(command, cwd=root, capture_output=True, text=True)
    name = " ".join(c for c in command if c.startswith("scripts/") or c.startswith("--") and c not in ("--no-project", "--with")) or command[-1][:60]
    print(f"{'ok    ' if done.returncode == 0 else 'FAILED'} {name} ({time.time() - started:.0f} s)", flush=True)
    return done.returncode == 0, done.stdout + done.stderr


def run(todo, root=ROOT, accept=False):
    """Run the stages; keep the new public files only when every step worked and the result looks right."""
    kept, refused = root / "data/out/before-refresh", root / "data/out/refused"

    def copy(source, target):
        """Copy the public folders from one place to another, replacing what was there."""
        for d in PUBLIC:
            if (source / d).exists():
                shutil.rmtree(target / d, ignore_errors=True)
                shutil.copytree(source / d, target / d)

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

    old = load(root)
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
    text = report(old, new)
    (root / "data/out/refresh.md").write_text(text, encoding="utf-8")
    print("\n" + text.split("\n## ")[0] + ("\nAccepted although: " + "; ".join(wrong) if wrong else "") + "\nDetails: data/out/refresh.md", flush=True)
    return True


if __name__ == "__main__":
    sys.exit(0 if run(stages("--offline" in sys.argv), accept="--accept" in sys.argv) else 1)
