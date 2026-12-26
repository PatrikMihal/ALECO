"""Check that every website on the map still answers, and catch parked or expired domains.

Output: data/checks/websites.csv  (url, ok, status, final_url, title, reason, checked)
The build drops websites marked ok=0, so the map never links to a dead or parked domain.
Run: python3 scripts/check_websites.py        (8 parallel requests, 20 s timeout, one GET per site)
"""
import concurrent.futures as cf
import csv
import json
import re
import ssl
import subprocess
import threading
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/checks/websites.csv"
UA = {"User-Agent": "Mozilla/5.0 (compatible; open-local-food-map/0.1; link check)",
      "Accept-Language": "sk,cs;q=0.8,en;q=0.5"}
PARKED = re.compile(r"doména (je )?na predaj|domain (is )?for sale|this domain|parked|parking|buy this domain|"
                    r"domena na prodej|registrácia domén|websupport\.sk - |coming soon|under construction|"
                    r"stránka sa pripravuje|pripravujeme|account suspended|index of /|default web site page|"
                    r"it works!|plesk|cpanel|hostcreators|domény a hosting|obchod bol už odstránený", re.I)  # the last one: Shoptet
BLOCKS_ROBOTS = (401, 403, 429, 503)  # the server is alive, it only refuses us
ARCHIVE = threading.Semaphore(2)  # at most two questions to the Internet Archive at a time
# The server picks up and drops the line. That says nothing about its other visitors: in 2026 the hosting company Webglobe answered none
# of our requests, not even from a browser, and 28 websites counted as dead although the Internet Archive kept seeing them. On some
# days it picks up and says nothing.
HANGS_UP = re.compile(r"EOF occurred|closed connection|reset by peer|handshake operation timed out", re.I)
# domains that were bought by somebody else, or lost their website; seen on the map in 2026
CASINO = re.compile(r"(online|zahrani[cč]n\w*|najlep\w+|bonus|kasa|bez depozytu)\W.*(casin|kas[ií]n|kasyn|kaszin)|"
                    r"(casin|kas[ií]n|kasyn|kaszin)\w*\W.*(online|bonus|hra[ťc]|slot|slovák|slovak)", re.I)
NO_CONTENT = re.compile(r"na tejto\s+doméne zatiaľ\s+nič nie je|a domain a rackhost|domain has expired|doména expirovala", re.I)


def lost(title, text):
    """True when the domain still answers but no longer shows the producer's own website: parked, empty or a casino."""
    return bool(PARKED.search(title) or CASINO.search(title) or NO_CONTENT.search(" ".join(text.split())))


def words(page):
    """What a visitor reads on a page: its text without styles, scripts, comments and tags."""
    return " ".join(re.sub(r"(?is)<(script|style)\b.*?</\1>|<!--.*?-->|<[^>]+>", " ", page).split())


def norm_url(u):
    """The first address of the field, with https:// when it has none."""
    u = u.strip().split(";")[0].strip()
    if not re.match(r"https?://", u, re.I):
        u = "https://" + u
    return u


def addresses(places, checks, before, sources):
    """The websites to test: those on the map and in the hand checks, and the dead websites and moved pages of last time while
    OpenStreetMap (sources: its raw data as text) still names them. The map drops those addresses, so without the last part they
    would come back with the next refresh."""
    found = {norm_url(p["website"]) for p in [*places, *checks] if p.get("website", "") not in ("", "-")}  # "-": taken away by hand
    gone = {r["url"] for r in before if r["ok"] == "0" or r["reason"].startswith("page gone")}
    return sorted(found | {u for u in gone if urllib.parse.urlsplit(u).netloc.removeprefix("www.") in sources})


def fetch(url, insecure=False, limit=65536):
    """Status, final address and the first part of a page (the title is near its beginning)."""
    ctx = ssl.create_default_context()
    if insecure:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20, context=ctx) as r:
        body = r.read(limit).decode("utf-8", "replace")
        return r.status, r.geturl(), body


def check(url):
    res = {"url": url, "ok": 0, "status": "", "final_url": "", "title": "", "reason": "",
           "checked": date.today().isoformat()}
    for attempt, insecure in ((1, False), (2, True)):
        try:
            status, final, body = fetch(url, insecure)
            m = re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S)
            title = " ".join((m.group(1) if m else "").split())[:120]
            res.update(status=status, final_url=final, title=title)
            text = title + " " + words(body)[:4000]
            if lost(title, text):
                res["reason"] = "parked or empty page"
            elif body.strip() and "<" not in body:  # a bare "OK" is what some servers tell robots; people get the website
                res.update(ok=1, reason="no page for robots, only: " + " ".join(body.split())[:40])
            elif not title and len(re.sub(r"\s+", "", text)) < 200 and "<script" not in body.lower():
                res["reason"] = "parked or empty page"
            else:
                res["ok"] = 1
                res["reason"] = "insecure certificate" if insecure else ""
            return res
        except urllib.error.HTTPError as e:
            res.update(status=e.code, reason=f"HTTP {e.code}")
            if e.code in BLOCKS_ROBOTS:
                res["ok"] = 1
            return res
        except ssl.SSLError as e:
            res["reason"] = f"SSL: {str(e)[:60]}"
            continue
        except Exception as e:  # noqa: BLE001
            msg = str(getattr(e, "reason", e))
            if "CERTIFICATE" in msg.upper() and not insecure:
                res["reason"] = "SSL certificate problem"
                continue
            res["reason"] = msg[:80]
            if url.startswith("https://") and not insecure:  # some small sites only speak http
                try:
                    status, final, body = fetch("http://" + url[8:])
                    res.update(ok=1, status=status, final_url=final, reason="http only")
                except Exception:  # noqa: BLE001
                    pass
            return res
    return res


def curl_status(url):
    """Second opinion from curl: some small sites fail Python's TLS checks but work in every browser."""
    try:
        out = subprocess.run(["curl", "-sL", "-m", "20", "-A", UA["User-Agent"], "-o", "/dev/null",
                              "-w", "%{http_code} %{url_effective}", url], capture_output=True, text=True, timeout=30)
        code, _, final = out.stdout.partition(" ")
        return int(code or 0), final
    except Exception:  # noqa: BLE001
        return 0, ""


def in_archive(url):
    """When the Internet Archive last saw a website working: (date, title, text), or ("", "", "")."""
    ask = "https://web.archive.org/cdx/search/cdx?output=json&fl=timestamp&filter=statuscode:200&limit=-1&url="
    with ARCHIVE:
        try:
            found = json.loads(fetch(ask + urllib.parse.quote(url, safe=""))[2] or "[]")
            if len(found) < 2:  # the first row holds the column names
                return "", "", ""
            stamp = found[-1][0]
            body = fetch(f"https://web.archive.org/web/{stamp}id_/{url}")[2]  # id_: the page as it was, without the archive's toolbar
        except Exception:  # noqa: BLE001  (the archive is slow or down: we know nothing)
            return "", "", ""
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", body)
    return f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}", " ".join(title[1].split())[:120] if title else "", words(body)[:4000]


def recheck(res):
    """A second look at a website that did not answer: curl, the home page, and for a silent server the Internet Archive."""
    if res["ok"] or res["reason"] == "parked or empty page":
        return res
    if "nodename nor servname" in res["reason"] or "Name or service not known" in res["reason"]:
        res["reason"] = "domain does not exist"
        return res
    code, final = curl_status(res["url"])
    if 200 <= code < 400:
        res.update(ok=1, status=code, final_url=final, reason="ok in curl (" + res["reason"][:40] + ")")
        return res
    parts = urllib.parse.urlsplit(res["url"])
    if parts.path not in ("", "/"):  # a deep link that moved: fall back to the home page
        root = f"{parts.scheme}://{parts.netloc}/"
        code, final = curl_status(root)
        if 200 <= code < 400 or code in BLOCKS_ROBOTS:
            res.update(ok=1, status=code, final_url=root, reason="page gone, home page works: use " + root)
    if not res["ok"] and not res["reason"].startswith("HTTP "):
        seen, title, text = in_archive(res["url"])
        lately = seen and (date.today() - date.fromisoformat(seen)).days < 400
        if seen and lost(title, text):
            res.update(title=title, reason="parked or empty page")
        elif lately or HANGS_UP.search(res["reason"]):
            known = f"the Internet Archive last saw it on {seen}" if seen else "the Internet Archive does not know it"
            res.update(ok=1, final_url=res["url"], title=title, reason=f"no answer to us; {known}")
    return res


def second_chance(res, fine):
    """Once more, at the end of the run, for a website that was fine last time (its address is in `fine`) and is dead now. The reason
    may be here: in December 2026 the computer fell asleep in the middle of a run, and four living websites counted as dead."""
    return recheck(check(res["url"])) if not res["ok"] and res["url"] in fine else res


def rows(path):
    """A CSV file as a list of rows, empty when there is none."""
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    """Test all websites and write down which ones answer."""
    places = [f["properties"] for f in json.loads((ROOT / "site/data/places.geojson").read_text(encoding="utf-8"))["features"]]
    raw = ROOT / "data/raw/osm_sk.json"
    before = rows(OUT)
    fine = {r["url"] for r in before if r["ok"] == "1"}
    urls = addresses(places, rows(ROOT / "data/checks/places_checks.csv"), before, raw.read_text(encoding="utf-8") if raw.exists() else "")
    print(f"checking {len(urls)} websites", flush=True)
    with cf.ThreadPoolExecutor(8) as ex:
        results = list(ex.map(check, urls))
        results = list(ex.map(recheck, results))
        results = list(ex.map(lambda r: second_chance(r, fine), results))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader()
        w.writerows(results)
    bad = [r for r in results if not r["ok"]]
    print(f"{len(results) - len(bad)} ok, {len(bad)} dead or parked", flush=True)
    for r in bad[:40]:
        print("  ", r["url"], "|", r["status"], "|", r["reason"], "|", r["title"][:50])


if __name__ == "__main__":
    main()
