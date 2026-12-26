"""Read the producers' own websites, so that we can check what each place sells, how and when.

For every place on the map that has a working website and has not been checked yet, it saves the text of the home page and of up
to four pages about selling, opening hours and contact. A person (or an assistant) then reads the short version and writes down
what the place says; accept() lets a line through only when its quote and phone number really stand on the saved page.

  python3 scripts/read_websites.py fetch              save the pages to data/raw/web (not published; respects robots.txt)
  python3 scripts/read_websites.py short 1 8          print the short version of part 1 of 8, for reading
  python3 scripts/read_websites.py accept < x.jsonl   check the notes against the pages and print them for scripts/checks.py set

One request per second and website, eight websites side by side. Facebook and Instagram pages are skipped: they need a login.
"""
import collections
import concurrent.futures as cf
import csv
import html
import json
import re
import ssl
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from build_seed import BUY_RX  # noqa: E402  (the words behind the map's "what do you want to buy?")
from check_websites import fetch, norm_url  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "data/raw/web"
ROBOT = "open-local-food-map"
WHOLE_PAGE = 3_000_000  # bytes; shop systems put a few hundred kilobytes of styles before the text
SOCIAL = re.compile(r"(facebook|instagram|fb|tiktok|youtube|google)\.(com|me|sk)$")
# links worth following, by their address or text (without diacritics)
ABOUT_SELLING = re.compile(r"kontakt|contact|predaj|e-?shop|obchod|otvarac|hodiny|produkt|vyrobk|ponuk|cennik|kupit|kupte|odber|vinotek|"
                           r"degustac|navstev|rozvoz|dovoz|trhy|o-nas|o nas|onas|about|nase-|shop|sortiment")
# lines worth reading: selling, times, places, phone numbers
USEFUL = re.compile(r"predaj|kupi|kupte|objedn|e-?shop|kosik|otvoren|zatvoren|otvarac|hodin|pondel|utor|stred[au]|stvrt|piatok|sobot|nedel|"
                    r"\bpo\b|\bpi\b|\bso\b|trh|rozvoz|dovoz|doruc|osobny odber|degustac|ochutnav|vinotek|automat|samozber|z dvora|"
                    r"velkoobchod|odberate|vykup|likvid|ukoncil|zrusen|tel\b|telef|mobil|\+421|\b09\d\d")
PRODUCTS = re.compile(r"mliek|syr|bryndz|jogurt|tvaroh|maslo|vajc|vajic|maso|udenin|klobas|hovadz|bravc|jahnac|med\b|medu|medov|ovoc|jablk|"
                      r"cucoried|malin|jahod|orech|zelenin|zemiak|cesnak|chlieb|pecivo|kolac|vino|vina|muka|olej|dzem|sirup|must|bylin|caj")


def fold(s):
    """Lower case without diacritics, for searching."""
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def readable(body):
    """The text a visitor reads, one line per paragraph."""
    body = re.sub(r"(?is)<(script|style|noscript|svg|template)\b.*?</\1\s*>|<!--.*?-->", " ", body)
    body = re.sub(r"(?i)<(br|/p|/li|/h\d|/tr|/div|/td|/dd|/section|/a)\b[^>]*>", "\n", body)
    text = html.unescape(re.sub(r"<[^>]+>", " ", body)).replace("\xa0", " ").replace("​", "")
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(dict.fromkeys(line for line in lines if len(line) > 1))  # menus repeat themselves


def links(base, body):
    """Pages of the same website that may say something about selling, the most promising first."""
    host = urllib.parse.urlsplit(base).netloc.removeprefix("www.")
    found = {}
    for href, text in re.findall(r"""(?is)<a\b[^>]*?href=["']([^"'#]+)[^>]*>(.*?)</a>""", body):
        url = urllib.parse.urljoin(base, html.unescape(href.strip()))
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or parts.netloc.removeprefix("www.") != host:
            continue
        if re.search(r"\.(pdf|jpe?g|png|docx?|xlsx?|zip|webp|mp4)$", parts.path, re.I):
            continue
        words = fold(urllib.parse.unquote(parts.path) + " " + re.sub(r"<[^>]+>", " ", text))
        if hits := len(set(ABOUT_SELLING.findall(words))):
            clean = urllib.parse.urlunsplit((*parts[:3], parts.query, ""))
            found[clean] = max(found.get(clean, 0), hits + (3 if re.search(r"predaj|otvarac|kupit|kontakt|contact", words) else 0))
    return sorted(found, key=lambda u: (-found[u], len(u)))


def read_page(url):
    """Final address and source of a page; a wrong certificate does not matter for reading what everybody can see."""
    try:
        _, final, body = fetch(url, limit=WHOLE_PAGE)
    except (ssl.SSLError, urllib.error.URLError) as e:
        if "certificate" not in str(e).lower():
            raise
        _, final, body = fetch(url, insecure=True, limit=WHOLE_PAGE)
    return final, body


def allowed(base):
    """What robots.txt says about our robot: a function that answers for one address."""
    robots = urllib.robotparser.RobotFileParser()
    try:
        status, _, body = fetch(urllib.parse.urljoin(base, "/robots.txt"))
        robots.parse(body.splitlines() if status == 200 and "<html" not in body[:500].lower() else [])
    except Exception:  # noqa: BLE001  (no robots.txt means everything is allowed)
        robots.parse([])
    return lambda url: robots.can_fetch(ROBOT, url)


def read_site(url, pages=5):
    """The home page and the pages about selling: [{url, title, text}]."""
    may = allowed(url)
    if not may(url):
        return []
    time.sleep(1)
    final, body = read_page(url)
    out, seen = [], set()
    for link in [final, *links(final, body)]:
        if len(out) == pages:
            break
        if link.rstrip("/") in seen or not may(link):
            continue
        seen.add(link.rstrip("/"))
        if link != final:
            time.sleep(1)
            try:
                _, body = read_page(link)
            except Exception:  # noqa: BLE001  (a broken link on their site)
                continue
        title = re.search(r"(?is)<title[^>]*>(.*?)</title>", body)
        out.append({"url": link, "title": " ".join(html.unescape(title[1]).split())[:120] if title else "", "text": readable(body)})
    return out


def short(pages, limit=2600):
    """The lines that matter, with their page address: selling, times, phone numbers and products."""
    out, left = [], limit
    for p in pages:
        lines = p["text"].split("\n")
        keep = [line for i, line in enumerate(lines) if USEFUL.search(fold(line)) or (PRODUCTS.search(fold(line)) and len(line) > 25)
                or i < 4 and len(line) > 30]
        part = f"[{p['url']}] {p['title']}\n" + "\n".join(line[:330] for line in keep)
        out.append(part[:max(0, left)])
        left -= len(part)
        if left <= 0:
            break
    return "\n".join(out)


def doubts(note, pages):
    """Reasons not to believe a note: its quote, phone number, a time of day or a kind of product is not on the saved pages."""
    squeeze = lambda s: re.sub(r"\s+", " ", s or "").strip().casefold()  # noqa: E731
    text = squeeze(" ".join(p["text"] for p in pages))
    digits = re.sub(r"\D", "", text)
    out = []
    quote = squeeze(note.get("quote"))
    if len(quote) < 8 or quote not in text:
        out.append("the quote is not on the page")
    phone = re.sub(r"\D", "", note.get("phone") or "")
    if phone and phone[-9:] not in digits:
        out.append("the phone number is not on the page")
    for hour, minute in dict.fromkeys(re.findall(r"(\d\d):(\d\d)", note.get("hours") or "")):
        # 08:30 is also written 8:30, 8.30, 8,30 or 8 30; 08:00 also 8 h, 8 hod, 8-12 or "od 8 do 12"
        full = rf"(?<!\d)0?{int(hour)}\s?[:.,h ]\s?{minute}(?!\d)"
        short_form = rf"|(?<!\d)0?{int(hour)}\s?(?:h|hod|-|–|—|do\b)|(?:-|–|—|\bod|\bdo)\s?0?{int(hour)}(?!\d)" if minute == "00" else ""
        if not re.search(full + short_form, text) and f"{hour}:{minute}" != "24:00":
            out.append(f"{hour}:{minute} is not on the page")
    offer, plain = fold(note.get("how")), fold(text)
    out += [f"no word about {group} on the page" for group, (words, _) in BUY_RX.items() if words.search(offer) and not words.search(plain)]
    return out


def todo():
    """Places with a working website of their own that nobody has checked yet."""
    places = [f["properties"] for f in json.loads((ROOT / "site/data/places.geojson").read_text(encoding="utf-8"))["features"]]
    with open(ROOT / "data/checks/places_checks.csv", encoding="utf-8") as f:
        done = {r["id"] for r in csv.DictReader(f) if r["status"]}
    return [p for p in places if p.get("website") and not p.get("web_dead") and p["id"] not in done
            and not SOCIAL.search(urllib.parse.urlsplit(norm_url(p["website"])).netloc)]


def save_site(url, places):
    """Read one website and keep its text for every place that uses it; what happened, once per place."""
    try:
        pages = read_site(url)
    except Exception as e:  # noqa: BLE001
        print(f"  {places[0]['name']}: {url}: {str(e)[:80]}", flush=True)
        return ["failed"] * len(places)
    for place in places:
        keep = {k: place.get(k, "") for k in ("id", "name", "obec", "category", "label", "website", "phone", "hours", "products")}
        (WEB / f"{place['id']}.json").write_text(json.dumps({**keep, "pages": pages}, ensure_ascii=False), encoding="utf-8")
    return ["read" if any(p["text"] for p in pages) else "empty"] * len(places)


def save_all(places):
    """Read the websites of all places not saved yet: eight hosts side by side, but one host only page after page. Counts the results."""
    hosts = {}
    for p in places:
        if not (WEB / f"{p['id']}.json").exists():
            url = norm_url(p["website"])
            hosts.setdefault(urllib.parse.urlsplit(url).netloc.removeprefix("www."), {}).setdefault(url, []).append(p)
    with cf.ThreadPoolExecutor(8) as ex:
        results = ex.map(lambda sites: [r for url, users in sites.items() for r in save_site(url, users)], hosts.values())
        return dict(collections.Counter(r for host in results for r in host))


def main(what, *args):
    """The three commands described at the top."""
    WEB.mkdir(parents=True, exist_ok=True)
    if what == "fetch":
        places = todo()
        print(f"{len(places)} places:", save_all(places))
    elif what == "short":
        part, parts = map(int, args)
        saved = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(WEB.glob("*.json"))]
        for s in [s for s in saved if any(p["text"] for p in s["pages"])][part - 1::parts]:
            known = "; ".join(f"{k}: {s[k]}" for k in ("label", "category", "products", "hours", "phone") if s.get(k))
            print(f"\n=== {s['id']} | {s['name']} | {s['obec']} | {known[:300]}\n{short(s['pages'])}")
    elif what == "accept":
        for line in filter(str.strip, sys.stdin):
            note = json.loads(line)
            pages = json.loads((WEB / f"{note['id']}.json").read_text(encoding="utf-8"))["pages"]
            if wrong := doubts(note, pages):
                print(f"left out {note['id']}: {', '.join(wrong)}", file=sys.stderr)
                continue
            print(json.dumps(note, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
