"""Write a page for every district with at least five places and for every product, so that people find them with a search engine.

Input : site/data/places.geojson, site/data/obce.json, data/raw/osm/admin_sk.json (borders of the districts)
Output: site/okres/<district>/index.html, site/okres/index.html, site/produkt/<product>/index.html, site/sitemap.xml
Run   : python3 scripts/build_pages.py      (part of scripts/refresh.py; run it yourself after you change a text here)

The pages are in Slovak, need no JavaScript and load nothing from other servers; the small maps are drawn into them. Phone
numbers are left out on purpose: a search engine would list them next to people's names, and on the map they are one click
away. Everything in site/okres and site/produkt is written here, so do not edit it by hand.
"""
import collections
import datetime
import html
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from admin import fold  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://patrikmihal.github.io/ALECO/"  # tests/test_address.py checks this address everywhere
ENOUGH = 5   # a page with fewer places would help nobody
OLD = 5      # years without an edit in OpenStreetMap; the same limit as on the card (app.js, "stale")
SOON = 60    # days: a certificate that ends earlier shows its last day, because the next refresh may come later
# colour group (site/style.css, app.js CAT_GROUP), its heading here and the types of places in it, in the order of the page
GROUPS = [("farms", "Farmy a výrobcovia", {"farm", "producer", "honey", "salas"}), ("vending", "Automaty", {"vending"}),
          ("markets", "Trhy", {"market"}), ("wine", "Vinárstva", {"winery"}),
          ("shops", "Obchody", {"organic_shop", "dairy", "deli", "butcher", "greengrocer"}), ("bakeries", "Pekárne", {"bakery"})]
GROUP_OF = {kind: group for group, _, kinds in GROUPS for kind in kinds}
# type of place: its name on the map (app.js STR.sk.cats), then one, two to four, five and more
KINDS = {
    "farm": ("Farma", "farma", "farmy", "fariem"),
    "producer": ("Výrobca potravín", "výrobca potravín", "výrobcovia potravín", "výrobcov potravín"),
    "honey": ("Včelár", "včelár", "včelári", "včelárov"),
    "salas": ("Salaš", "salaš", "salaše", "salašov"),
    "vending": ("Mliečny automat", "automat", "automaty", "automatov"),
    "market": ("Trh", "trh", "trhy", "trhov"),
    "winery": ("Vinárstvo", "vinárstvo", "vinárstva", "vinárstiev"),
    "organic_shop": ("Bio obchod", "bio obchod", "bio obchody", "bio obchodov"),
    "dairy": ("Mliečne výrobky a syry", "predajňa syrov a mlieka", "predajne syrov a mlieka", "predajní syrov a mlieka"),
    "deli": ("Lahôdky", "predajňa lahôdok", "predajne lahôdok", "predajní lahôdok"),
    "butcher": ("Mäsiarstvo", "mäsiarstvo", "mäsiarstva", "mäsiarstiev"),
    "greengrocer": ("Ovocie a zelenina", "predajňa ovocia a zeleniny", "predajne ovocia a zeleniny", "predajní ovocia a zeleniny"),
    "bakery": ("Pekáreň", "pekáreň", "pekárne", "pekární"),
}
PLACES = ("miesto", "miesta", "miest")
# product (the map's ?co=): folder, name in lists, heading of the page, "places ..."
PRODUCTS = {
    "mlieko": ("mlieko", "Mlieko", "Mlieko z fariem a mliečnych automatov", "s mliekom"),
    "syr": ("syry", "Syry", "Syry od výrobcov a zo salašov", "so syrmi"),
    "vajcia": ("vajcia", "Vajcia", "Vajcia z fariem", "s vajciami"),
    "maso": ("maso", "Mäso", "Mäso a údeniny z fariem a miestnych mäsiarstiev", "s mäsom"),
    "med": ("med", "Med", "Med od včelárov", "s medom"),
    "ovocie": ("ovocie", "Ovocie", "Ovocie od pestovateľov", "s ovocím"),
    "zelenina": ("zelenina", "Zelenina", "Zelenina od pestovateľov", "so zeleninou"),
    "pecivo": ("pecivo", "Pečivo", "Chlieb a pečivo z miestnych pekární", "s pečivom"),
    "vino": ("vino", "Víno", "Víno od vinárov", "s vínom"),
}
REGIONS = ["Bratislavský", "Trnavský", "Trenčiansky", "Nitriansky", "Žilinský", "Banskobystrický", "Prešovský", "Košický"]
# words in opening hours; the same as on the card (site/hours.js WORDS_SK), tests/test_build_pages.py compares the two
HOURS = {"Mo": "Po", "Tu": "Ut", "We": "St", "Th": "Št", "Fr": "Pi", "Sa": "So", "Su": "Ne", "PH": "sviatky", "off": "zatvorené", "closed": "zatvorené", "24/7": "nonstop",
         "Jan": "jan.", "Feb": "feb.", "Mar": "mar.", "Apr": "apr.", "May": "máj", "Jun": "jún", "Jul": "júl", "Aug": "aug.", "Sep": "sep.",
         "Oct": "okt.", "Nov": "nov.", "Dec": "dec."}


# ---------------------------------------------------------------- words ----------------------------------------------------
def esc(text):
    """Text that is safe inside a page."""
    return html.escape(str(text), quote=True)


def slug(name):
    """The folder of a page: "Nové Mesto nad Váhom" becomes nove-mesto-nad-vahom."""
    return re.sub(r"[^a-z0-9]+", "-", fold(name)).strip("-")


def plural(n, forms):
    """The right one of three Slovak forms: for 1, for 2 to 4, for all other numbers."""
    return forms[0 if n == 1 else 1 if 2 <= n <= 4 else 2]


def count(n, kind):
    """"3 farmy"."""
    return f"{n} {plural(n, KINDS[kind][1:])}"


def number(n):
    """"1 362", with a space that does not break the line."""
    return f"{n:,}".replace(",", "\u00a0")


def tie(text):
    """Keep one-letter words and numbers on the same line as the next word."""
    return re.sub(r"(?<![^\s(])([aikosuvz]|\d+|\d+\u00a0\d+) ", "\\1\u00a0", text, flags=re.I)


def day(iso):
    """"6. 1. 2027"."""
    d = datetime.date.fromisoformat(iso)
    return f"{d.day}.\u00a0{d.month}.\u00a0{d.year}"


def listed(items):
    """"a, b a c"."""
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " a " + items[-1]


def most(places):
    """The most common types: "12 fariem, 3 trhy, 2 vinárstva a ďalšie"."""
    kinds = collections.Counter(p["category"] for p in places).most_common()
    words = [count(k, kind) for kind, k in kinds[:3]]
    return ", ".join(words) + " a ďalšie" if len(kinds) > 3 else listed(words)


def hours(text):
    """Opening hours in Slovak, the same way as on the card (site/hours.js words)."""
    text = re.sub(r'\bopen (?=")', "", text)
    text = re.sub(r"\bweek (\d+)-(\d+)/2\b", lambda m: f"{'nepárne' if int(m[1]) % 2 else 'párne'} týždne {int(m[1])}-{int(m[2])}", text)
    text = re.sub(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d\d?)(?!\d|:\d)", lambda m: f"{int(m[2])}. {m[1]}", text)
    text = re.sub(r"24/7|\b(?:" + "|".join(k for k in HOURS if k.isalpha()) + r")\b", lambda m: HOURS[m[0]], text)
    return re.sub(r"(?<=\S)-(?=\S)", "–", re.sub(r",(?=\S)", ", ", text))


def short(text, limit=110):
    """A long product list cut between two products (they are divided by semicolons when their names contain commas)."""
    text = re.sub(r" a ďalšie \(\d+\)$", "", text)
    return text if len(text) <= limit else text[:limit].rsplit(";" if ";" in text else ",", 1)[0].rstrip(" ,;") + "…"


def area(p):
    """The page a place belongs to: its district; the city districts of Bratislava and Košice are one page each."""
    return re.sub(r"^(Bratislava|Košice) [IV]+$", r"\1", p["okres"])


def inside(name):
    """"in Levice" in Slovak."""
    return {"Bratislava": "v Bratislave", "Košice": "v Košiciach"}.get(name, f"v okrese {name}")


def village(p):
    """The municipality as people write it; in the two cities only the borough."""
    return p["obec"].split("-", 1)[1] if re.match(r"(Bratislava|Košice)-", p["obec"]) else p["obec"]


# ---------------------------------------------------------------- one place ------------------------------------------------
def row(p, up, with_district=False, updated=None):
    """A place in a list; up is the way back to the front page ("../../"), updated the day of the data."""
    today = datetime.date.fromisoformat(updated) if updated else datetime.date.today()
    label = p.get("label") or KINDS[p["category"]][0]
    where = p["obec"] + (f", okres {p['okres']}" if with_district and area(p) != p["obec"] and not p["obec"].startswith(area(p) + "-") else "")
    street = p.get("address", "")
    if street.startswith(p["obec"] + " "):  # a village without streets: "Brezany 204"
        where = street + where[len(p["obec"]):]
    elif street and not p.get("approx") and fold(p["obec"]) not in fold(street):
        where = f"{street}, {where}"
    lines = []
    if p.get("how"):
        lines.append(esc(p["how"]))
    elif p.get("products"):
        lines.append(("Vyrábajú: " if p["source"] == "traces" else "Ponuka: ") + esc(short(p["products"])))
    if p.get("hours"):
        lines.append(esc(hours(p["hours"])).replace("–", "–\u2060"))  # word joiner: "08:30–12:00" stays on one line
    edited = int(p.get("osm_edited", "9999")[:4])
    if p.get("seen"):
        lines.append(f"Posledná úradná kontrola {day(p['seen'])}.")
    if p.get("web_dead"):
        lines.append("Ich web už nefunguje, pred cestou si miesto overte.")
    elif edited <= today.year - OLD and not p.get("checked") and not p.get("seen"):  # a hand check or an inspector is newer than the map's own date
        lines.append(f"Pred cestou overte, údaje z roku {edited}.")
    if p.get("bio") and p.get("cert_expires", "9999") <= (today + datetime.timedelta(SOON)).isoformat():
        lines.append(f"Certifikát BIO platí do {day(p['cert_expires'])}.")
    marks = ('<span class="bio-mini">BIO</span>' if p.get("bio") else "") + ('<span class="ok-mini">overené</span>' if p.get("checked") else "")
    web = f' <a class="web" href="{esc(p["website"])}" target="_blank" rel="noopener">web</a>' if re.match(r"https?://", p.get("website", "")) else ""
    return (f'<li><span class="dot g-{GROUP_OF[p["category"]]}"></span><div><a class="name" href="{up}?miesto={esc(p["id"])}">{esc(p["name"])}</a>{marks}'
            f'<p class="where">{esc(label)}, {esc(where)}{web}</p>' + "".join(f"<p>{line}</p>" for line in lines) + "</div></li>")


# ---------------------------------------------------------------- small maps -----------------------------------------------
def simpler(ring, tolerance):
    """A border with fewer points: a point goes when it lies almost on the line between the ones that stay (Douglas-Peucker)."""
    def thin(points):
        """An open line."""
        (ax, ay), (bx, by) = points[0], points[-1]
        length = math.hypot(bx - ax, by - ay)
        far, at = 0, 0
        for i, (x, y) in enumerate(points[1:-1], 1):
            d = abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / length if length else math.hypot(x - ax, y - ay)
            if d > far:
                far, at = d, i
        return [points[0], points[-1]] if far <= tolerance else thin(points[:at + 1])[:-1] + thin(points[at:])
    points = [list(p) for p in ring]
    if len(points) < 5:
        return points
    half = max(range(len(points)), key=lambda i: math.hypot(points[i][0] - points[0][0], points[i][1] - points[0][1]))
    return thin(points[:half + 1])[:-1] + thin(points[half:])


class Sheet:
    """Turns longitude and latitude into a drawing of the given width."""

    def __init__(self, rings, width=640, edge=16):
        xs, ys = [p[0] for r in rings for p in r], [p[1] for r in rings for p in r]
        self.x0, self.y1, self.edge = min(xs), max(ys), edge
        self.flat = math.cos(math.radians((min(ys) + max(ys)) / 2))  # a degree to the east is shorter than one to the north
        self.scale = (width - 2 * edge) / ((max(xs) - min(xs)) * self.flat)
        self.width, self.height = width, round((max(ys) - min(ys)) * self.scale + 2 * edge)

    def at(self, lon, lat):
        """Where a point lies on the sheet."""
        return round((lon - self.x0) * self.flat * self.scale + self.edge, 1), round((self.y1 - lat) * self.scale + self.edge, 1)

    def path(self, ring):
        """A border as an SVG path."""
        return "M" + "L".join("{:g} {:g}".format(*self.at(*p)) for p in ring[:-1]) + "Z"


def labels(names, dots, width):
    """Where the village names go: above, below or beside the village, wherever they hide the fewest dots; [(name, x, y)].
    A name that would cover another one is left out."""
    placed, taken = [], []
    for name, x, y in names:
        half = 4.4 * len(name)  # half its width at 14 px (site/pages.css .names)
        best = None
        for dx, dy in ((0, -12), (0, 24), (half + 12, 5), (-half - 12, 5), (0, -26), (0, 38), (half + 26, 5), (-half - 26, 5)):
            cx, cy = min(max(x + dx, half + 4), width - half - 4), max(y + dy, 16)
            box = (cx - half, cy - 15, cx + half, cy + 5)
            if any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3] for b in taken):
                continue
            hidden = sum(box[0] - 5 < px < box[2] + 5 and box[1] - 5 < py < box[3] + 5 for px, py in dots)
            if best is None or hidden < best[0]:
                best = (hidden, cx, cy, box)
        if best:
            taken.append(best[3])
            placed.append((name, round(best[1], 1), round(best[2], 1)))
    return placed


def drawing(rings, places, label, names=(), tolerance=0.002, size=5, width=460):
    """A district (or the whole country) with a dot for every place. names: [(text, lon, lat)], the most important first."""
    sheet = Sheet(rings, width)
    order = [g for g, _, _ in GROUPS][::-1]  # bakeries are the most common, so they go underneath
    dots = "".join('<circle class="g-{}" cx="{:g}" cy="{:g}" r="{}"/>'.format(GROUP_OF[p["category"]], *sheet.at(p["lon"], p["lat"]), size)
                   for p in sorted(places, key=lambda p: order.index(GROUP_OF[p["category"]])))
    at = labels([(name, *sheet.at(lon, lat)) for name, lon, lat in names], [sheet.at(p["lon"], p["lat"]) for p in places], sheet.width)
    texts = [f'<text x="{x:g}" y="{y:g}">{esc(name)}</text>' for name, x, y in at]
    land = "".join(f'<path d="{sheet.path(simpler(r, tolerance))}"/>' for r in rings)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" class="drawing" viewBox="0 0 {sheet.width} {sheet.height}" role="img" aria-label="{esc(label)}">'
            f'<g class="land">{land}</g>{dots}<g class="names">{"".join(texts)}</g></svg>')


def neighbours(borders):
    """Which areas share a border: {name: {names}}. Two borders touch when they pass through the same small cells."""
    cells = collections.defaultdict(set)
    for name, rings in borders.items():
        for ring in rings:
            for (x, y), (x2, y2) in zip(ring, ring[1:]):
                steps = int(max(abs(x2 - x), abs(y2 - y)) / 0.002) + 1
                for s in range(steps):
                    cells[round((x + (x2 - x) * s / steps) / 0.003), round((y + (y2 - y) * s / steps) / 0.003)].add(name)
    shared = collections.Counter((a, b) for names in cells.values() for a in names for b in names if a != b)
    out = collections.defaultdict(set)
    for (a, b), n in shared.items():
        if n >= 3:  # more than one common corner
            out[a].add(b)
    return out


# ---------------------------------------------------------------- pages ----------------------------------------------------
def page(path, title, text, body, versions, updated):
    """A whole page. path is its folder below the front page, such as okres/levice."""
    up = "../" * (path.count("/") + 1)
    return f"""<!doctype html>
<html lang="sk">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)} | ALECO</title>
  <meta name="description" content="{esc(text)}">
  <link rel="canonical" href="{SITE}{path}/">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="ALECO">
  <meta property="og:locale" content="sk_SK">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(text)}">
  <meta property="og:url" content="{SITE}{path}/">
  <meta property="og:image" content="{SITE}og.png">
  <link rel="icon" href="{up}favicon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="{up}apple-touch-icon.png">
  <meta name="theme-color" content="#eef1ea" media="(prefers-color-scheme: light)">
  <meta name="theme-color" content="#14221c" media="(prefers-color-scheme: dark)">
  <link href="{up}fonts/fonts.css" rel="stylesheet">
  <link href="{up}style.css?v={versions["style.css"]}" rel="stylesheet">
  <link href="{up}pages.css?v={versions["pages.css"]}" rel="stylesheet">
</head>
<body>
  <!-- written by scripts/build_pages.py: change it there, not here -->
  <div class="page">
    <header class="top"><a class="brand" href="{up}">ALECO</a> <a href="{up}">Mapa celého Slovenska</a></header>
    <main>
{body}
    </main>
    <footer class="foot">
      <p><a href="{up}okres/">Všetky okresy a produkty</a></p>
      <p><a href="{up}pre-farmarov/">Predávate jedlo, ktoré sami vyrábate? Skontrolujte si údaje</a></p>
      <p><a href="{up}#sukromie">Súkromie a podmienky</a></p>
      <p class="small">Údaje: <a href="https://www.openstreetmap.org/copyright">© prispievatelia OpenStreetMap</a> (ODbL), register ekologických certifikátov EÚ a register prevádzok Štátnej veterinárnej a potravinovej správy SR. Môžu byť neúplné alebo neaktuálne, pred cestou si ich overte u predajcu. Aktualizované {day(updated)}.</p>
    </footer>
  </div>
  <script data-goatcounter="https://aleco-sk.goatcounter.com/count" async src="{up}vendor/goatcounter/count.js"></script>
</body>
</html>
"""


def by_group(places):
    """The places of each colour group, sorted by village and name: [(group, heading, places)]."""
    return [(group, heading, sorted((p for p in places if p["category"] in kinds), key=lambda p: (fold(village(p)), fold(p["name"]))))
            for group, heading, kinds in GROUPS if any(p["category"] in kinds for p in places)]


CERT_NOTE = ('<p class="note">Pečiatka BIO znamená platný certifikát v registri EÚ. Z neho vieme, čo výrobca vyrába, ale nie, či predáva aj priamo. '
             "Ak pri ňom nie je „overené“, pred cestou sa ho na to spýtajte.</p>")


def district_page(name, places, rings, names, around, versions, updated):
    """All places in one district, by type."""
    kinds = collections.Counter(p["category"] for p in places)
    n = len(places)
    title = f"{name if inside(name) != f'v okrese {name}' else f'Okres {name}'}: " + listed(h.lower() if g != "farms" else "farmy" for g, h, _ in sorted(
        by_group(places), key=lambda g: -len(g[2]))[:3])
    what = listed(count(k, kind) for kind, k in kinds.most_common())
    text = f"Kde {inside(name)} kúpiť jedlo od miestnych výrobcov: {most(places)}. Adresy, otváracie hodiny a mapa, zadarmo a bez reklám."
    seat = name.replace("-okolie", "") if name != "Košice-okolie" else ""
    link = f"../../?kde={esc(seat)}&amp;okres={esc(name)}" if seat and seat not in ("Bratislava", "Košice") else f"../../?kde={esc(seat)}" if seat else "../../?kde=Ko%C5%A1ice"
    sections = "\n".join(f'      <section id="{g}">\n        <h2>{h} <span class="n">{len(ps)}</span></h2>\n        <ul class="places">\n'
                         + "\n".join("          " + row(p, "../../", updated=updated) for p in ps) + "\n        </ul>\n      </section>" for g, h, ps in by_group(places))
    jumps = "".join(f'<a class="chip" href="#{g}"><span class="dot g-{g}"></span>{h} <span class="n">{len(ps)}</span></a>' for g, h, ps in by_group(places))
    note = "\n      " + CERT_NOTE if any(p.get("cert") and not p.get("checked") for p in places) else ""
    beside = ("\n      <h2>Susedné okresy</h2>\n      <p class=\"links\">" + " ".join(f'<a href="../{slug(a)}/">{esc(a)}</a> <span class="n">{k}</span>' for a, k in around) + "</p>") if around else ""
    body = f"""      <div class="hero">
        <div>
          <h1>{tie(f"Lokálne jedlo {inside(name)}")}</h1>
          <p class="lede">{tie(f"{n} {plural(n, PLACES)}, kde sa predáva alebo vyrába miestne jedlo: {what}.")}</p>
          <p><a class="btn" href="{link}">Otvoriť na mape</a></p>
          <nav class="chips" aria-label="Druhy miest">{jumps}</nav>
        </div>
        {drawing(rings, places, f"Mapa: {n} {plural(n, PLACES)} {inside(name)}", names)}
      </div>
{sections}{note}{beside}"""
    return title, text, body


def product_page(key, places, regions, versions, updated):
    """All places with one product, by region and district."""
    _, name, heading, with_it = PRODUCTS[key]
    n, areas = len(places), {area(p) for p in places}
    kinds = collections.Counter(p["category"] for p in places)
    text = f"{number(n)} {plural(n, PLACES)} {with_it} na celom Slovensku: {most(places)}. Adresy, otváracie hodiny a mapa, zadarmo a bez reklám."
    parts, jumps = [], []
    for kraj in REGIONS:
        ps = sorted((p for p in places if p["kraj"] == kraj), key=lambda p: (fold(area(p)), fold(village(p)), fold(p["name"])))
        if ps:
            jumps.append(f'<a class="chip" href="#{ps[0]["kraj_id"]}">{kraj} <span class="n">{len(ps)}</span></a>')
            parts.append(f'      <section id="{ps[0]["kraj_id"]}">\n        <h2>{kraj} kraj <span class="n">{len(ps)}</span></h2>\n        <ul class="places">\n'
                         + "\n".join("          " + row(p, "../../", with_district=True, updated=updated) for p in ps) + "\n        </ul>\n      </section>")
    note = "\n      " + CERT_NOTE if any(p.get("cert") and not p.get("checked") for p in places) else ""
    lede = (f"{'Na mape je' if n == 1 or n > 4 else 'Na mape sú'} {number(n)} {plural(n, PLACES)} {with_it} v {len(areas)} {'okrese' if len(areas) == 1 else 'okresoch'} Slovenska: "
            f"{listed(count(k, kind) for kind, k in kinds.most_common())}.")
    body = f"""      <div class="hero">
        <div>
          <h1>{tie(heading)}</h1>
          <p class="lede">{tie(lede)}</p>
          <p><a class="btn" href="../../?co={key}">Otvoriť na mape</a></p>
          <nav class="chips" aria-label="Kraje">{"".join(jumps)}</nav>
        </div>
        {drawing(regions, places, f"Mapa Slovenska: {n} {plural(n, PLACES)} {with_it}", tolerance=0.008, width=640)}
      </div>
{chr(10).join(parts)}{note}"""
    return f"{heading}", text, body


def overview_page(areas, borders, products, krajs):
    """All districts with their numbers, and the products."""
    total = sum(areas.values())
    rings = [r for rs in borders.values() for r in rs]
    sheet = Sheet(rings)
    most = max(areas.values())
    shapes = []
    for name, rs in sorted(borders.items()):
        n = areas.get(name, 0)
        shape = "".join(f'<path d="{sheet.path(simpler(r, 0.006))}"/>' for r in rs)
        shade = f' style="--n:{round(0.12 + 0.78 * math.sqrt(n / most), 2)}"' if n else ' style="--n:0.04"'
        label = f"<title>{esc(name)}: {n} {plural(n, PLACES)}</title>"
        shapes.append(f'<a href="{slug(name)}/"{shade}>{label}{shape}</a>' if n >= ENOUGH else f"<g{shade}>{label}{shape}</g>")
    lists = []
    for kraj in REGIONS:
        names = sorted((a for a in areas if krajs[a] == kraj), key=fold)
        if names:
            lists.append(f'        <section><h2>{kraj} kraj</h2><ul class="links">' + "".join(
                (f'<li><a href="{slug(a)}/">{esc(a)}</a>' if areas[a] >= ENOUGH else f'<li><a href="../?kde={esc(a)}">{esc(a)}</a>') + f' <span class="n">{areas[a]}</span></li>' for a in names) + "</ul></section>")
    goods = "".join(f'<a class="chip" href="../produkt/{PRODUCTS[k][0]}/">{PRODUCTS[k][1]} <span class="n">{n}</span></a>' for k, n in products.items())
    text = f"Farmy, mliečne automaty, trhy, vinárstva a pekárne vo všetkých okresoch Slovenska: {number(total)} miest s adresami, otváracími hodinami a mapou. Zadarmo a bez reklám."
    body = f"""      <div class="hero">
        <div>
          <h1>Lokálne jedlo podľa okresov</h1>
          <p class="lede">{tie(f"{number(total)} miest, kde sa predáva alebo vyrába miestne jedlo. Vyberte si okres alebo to, čo chcete kúpiť.")}</p>
          <nav class="chips" aria-label="Produkty">{goods}</nav>
        </div>
        <svg xmlns="http://www.w3.org/2000/svg" class="drawing districts" viewBox="0 0 {sheet.width} {sheet.height}" role="img" aria-label="Mapa okresov Slovenska, tmavšie majú viac miest">{"".join(shapes)}</svg>
      </div>
      <div class="regions">
{chr(10).join(lists)}
      </div>"""
    return "Lokálne jedlo podľa okresov Slovenska", text, body


def save(path, text):
    """Write a file only when its text changed."""
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def build(places, admin, villages, site, updated, versions):
    """Write all pages and the site map; pages that are no longer needed go."""
    areas = collections.Counter(area(p) for p in places)
    krajs = {area(p): p["kraj"] for p in places}
    borders = collections.defaultdict(list)
    for a in admin:
        if a["level"] == "6":
            borders[area({"okres": a["name"].removeprefix("okres ")})] += a["rings"]
    beside = neighbours(borders)
    centres = {(name, okres): (lon, lat) for name, okres, lon, lat in villages}
    pages = {}
    for name in sorted(areas):
        if areas[name] < ENOUGH:
            continue
        here = [p for p in places if area(p) == name]
        towns = collections.Counter((p["obec"], p["okres"]) for p in here).most_common(7)
        names = [(o.split("-", 1)[1] if re.match(r"(Bratislava|Košice)-", o) else o, *centres[o, k]) for (o, k), _ in towns if (o, k) in centres]
        around = sorted(((a, areas[a]) for a in beside[name] if areas[a] >= ENOUGH), key=lambda x: fold(x[0]))
        pages[f"okres/{slug(name)}"] = district_page(name, here, borders[name], names, around, versions, updated)
    country = [r for rs in borders.values() for r in rs]
    products = {k: [p for p in places if k in (p.get("buy") or [])] for k in PRODUCTS}
    products = {k: ps for k, ps in products.items() if ps}
    for key, ps in products.items():
        pages[f"produkt/{PRODUCTS[key][0]}"] = product_page(key, ps, country, versions, updated)
    pages["okres"] = overview_page(areas, borders, {k: len(ps) for k, ps in products.items()}, krajs)
    for path, (title, text, body) in pages.items():
        save(site / path / "index.html", page(path, title, text, body, versions, updated))
    # Only pages written here live in these folders, so everything else goes: old pages, and the copies ("index 2.html") that iCloud
    # makes when files are deleted and written again at once. That is also why nothing is deleted before the writing.
    for file in [*(site / "okres").rglob("*"), *(site / "produkt").rglob("*")]:
        if file.is_file() and not (file.name == "index.html" and file.parent.relative_to(site).as_posix() in pages):
            file.unlink()
    for folder in sorted([*(site / "okres").rglob("*/"), *(site / "produkt").rglob("*/")], reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()
    addresses = ["", "pre-farmarov/", *(f"{path}/" for path in sorted(pages))]
    save(site / "sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(
        f"  <url><loc>{SITE}{a}</loc><lastmod>{updated}</lastmod></url>\n" for a in addresses) + "</urlset>\n")
    return pages


def inputs():
    """The published places, the borders of the districts and the list of municipalities."""
    data = json.loads((ROOT / "site/data/places.geojson").read_text(encoding="utf-8"))
    places = [{**f["properties"], "lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]} for f in data["features"]]
    return (places, json.loads((ROOT / "data/raw/osm/admin_sk.json").read_text(encoding="utf-8")),
            json.loads((ROOT / "site/data/obce.json").read_text(encoding="utf-8")))


def stamps():
    """The day of the data, and the version numbers of the styles as the pages written by hand give them."""
    data = json.loads((ROOT / "site/data/places.geojson").read_text(encoding="utf-8"))
    front, farmers = ((ROOT / "site" / page).read_text(encoding="utf-8") for page in ("index.html", "pre-farmarov/index.html"))
    return data["metadata"]["generated"], {"style.css": re.search(r"style\.css\?v=(\d+)", front)[1], "pages.css": re.search(r"pages\.css\?v=(\d+)", farmers)[1]}


def main():
    """Read the map's data and write the pages."""
    site = ROOT / "site"
    pages = build(*inputs(), site, *stamps())
    size = sum((site / path / "index.html").stat().st_size for path in pages)
    print(f"{len(pages)} pages, {size // 1024} KB")


if __name__ == "__main__":
    main()
