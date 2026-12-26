"""Download the open datasets the map is built from.

  - Geofabrik Slovakia extract of OpenStreetMap (ODbL, about 350 MB) -> the cache folder in scripts/paths.py. Downloaded only
    when the server has a newer one, continued after a broken connection, and checked before it replaces the old file.
  - GeoNames Slovakia places and postcodes (CC BY 4.0) -> data/raw/geonames, for offline village and postcode search

Run: python3 scripts/fetch_sources.py            (GeoNames is skipped when it is already there; --force refreshes it too)
"""
import hashlib
import sys
import time
import urllib.error
import urllib.request
import zipfile

from paths import PBF, ROOT

RAW = ROOT / "data/raw"
UA = {"User-Agent": "open-local-food-map/0.1 (non-commercial open-data project)"}
PBF_URL = "https://download.geofabrik.de/europe/slovakia-latest.osm.pbf"
GEONAMES = {"places": "https://download.geonames.org/export/dump/SK.zip",
            "postal": "https://download.geonames.org/export/zip/SK.zip"}


def download(url, part, tries=8):
    """Fetch url into the file part, continuing where an earlier try stopped."""
    for attempt in range(tries):
        have = part.stat().st_size if part.exists() else 0
        try:
            req = urllib.request.Request(url, headers={**UA, **({"Range": f"bytes={have}-"} if have else {})})
            with urllib.request.urlopen(req, timeout=60) as r, open(part, "ab" if r.status == 206 else "wb") as f:
                whole = (have if r.status == 206 else 0) + int(r.headers.get("Content-Length") or 0)
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            size = part.stat().st_size
            if size >= whole:  # Python ends the loop above without an error when the connection is cut
                return
            print(f"try {attempt + 1}: the connection broke at {size:,} of {whole:,} bytes", flush=True)
        except urllib.error.HTTPError as e:
            if e.code == 416:  # nothing left to fetch
                return
            print(f"try {attempt + 1}: {e}", flush=True)
        except OSError as e:
            print(f"try {attempt + 1}: {e}", flush=True)
        time.sleep(5 * (attempt + 1))
    sys.exit(f"could not download {url}")


def md5(path):
    """The checksum Geofabrik publishes for the file."""
    h = hashlib.md5()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def extract():
    """The newest OpenStreetMap extract, or nothing to do when we already have it."""
    PBF.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(PBF_URL + ".md5", headers=UA), timeout=60) as r:
        want = r.read().decode().split()[0]
    known = PBF.with_name(PBF.name + ".md5")
    if PBF.exists() and known.exists() and known.read_text().split()[0] == want:
        print("the OpenStreetMap extract is already the newest one", flush=True)
        return
    part = PBF.with_name(f"{want}.part")  # named after its checksum: a half-finished file of another day is not continued
    download(PBF_URL, part)
    if md5(part) != want:
        part.unlink()
        sys.exit("the OpenStreetMap extract arrived damaged; run again (the old one was kept)")
    part.replace(PBF)
    known.write_text(want + "\n")
    print(f"new OpenStreetMap extract: {PBF} ({PBF.stat().st_size // 2**20} MB)", flush=True)


def main():
    """Fetch everything that is missing or out of date."""
    extract()
    for name, url in GEONAMES.items():
        target = RAW / "geonames" / name / "SK.txt"
        if "--force" in sys.argv or not target.exists():
            part = RAW / "geonames" / f"SK_{name}.zip.part"
            part.parent.mkdir(parents=True, exist_ok=True)
            part.unlink(missing_ok=True)
            download(url, part)
            with zipfile.ZipFile(part) as z:  # a damaged file stops here, before the old one is touched
                z.extract("SK.txt", target.parent)
            part.replace(part.with_suffix(""))
            print(f"unpacked {target}", flush=True)


if __name__ == "__main__":
    main()
