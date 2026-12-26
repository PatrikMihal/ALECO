"""Find farm shops, milk vending machines and sales from the yard in the public register of the food inspectors (ŠVPS SR).

The State Veterinary and Food Administration publishes for every company its registered establishments with their addresses
(https://svps.sk/prevadzky-za-subjekt/?ico=...) and for every establishment the dates of its inspections. A recent inspection is
the best public sign that a vending machine or a farm shop really operates. We ask only about farming and food companies and
cooperatives, never about private persons (sole traders), and we do not keep the results of inspections.

  python3 scripts/food_register.py companies   ask about the companies (one at a time, with a pause; can be stopped and continued)
  python3 scripts/food_register.py visits      ask for the last inspection of the establishments that sell to people
  python3 scripts/food_register.py list        write data/out/food_register.csv, for reading and checking by hand
  python3 scripts/food_register.py renew       newer inspections of the places we show (part of scripts/refresh.py; some minutes)

Everything downloaded stays in data/raw/svps (not published).
"""
import collections
import csv
import html
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/svps"
SITE = "https://svps.sk"
HEADERS = {"User-Agent": "open-local-food-map/0.1 (non-commercial open-data project)"}
PAUSE = 1.0  # seconds between two questions
OUR_LISTS = ("data/checks/added_places.csv", "data/checks/places_checks.csv")  # where the register's places on our map are written down
# main activities (NACE names) of companies that may sell their own food to people. Grain farms sell to mills, so they are left out;
# cooperatives with a farm are asked whatever activity they entered
FARMING = re.compile(r"^(Zmiešané hospodárstvo|Chov (?!koní)|Pestovanie (?!obilnín|ryže|plodín na vlákno)|Výroba mliečnych|Výroba hroznového vína|"
                     r"Výroba muštu|Riečna akvakultúra|Spracovanie a konzervovanie (mäsa|hydin|ovocia|zeleniny|zemiakov)|"
                     r"Iné spracovanie a konzervovanie|Spracovanie mäsových)")
FARM_NAME = re.compile(r"roľníck|poľnohosp|agro|\bRD\b|\bPD\b|\bPDP\b|farma|družstvo podielnikov|vinohradn|ovocin|chovate", re.I)
NOT_FOR_SHOPPERS = re.compile(r"kŕm|krm(iv|ív)|osiv|hnojiv|jedáleň|jedáln|reštaur|pohost|hostin|bufet|kávov|nápojov|veľkoobch|bitúnok$|"
                              r"čerpac|penzión|hotel|kantín|kuchyň|kaviareň|bar\b|cukráreň", re.I)
# sale without a fixed place: vans, fairs, e-shops ("ambul" because the register has the word in several spellings)
NO_FIXED_PLACE = re.compile(r"ambul|pojazdn|mobiln|z auta|intern[eo]t|jarmo|\btrhy\b|príležitost|počas|burčiak", re.I)

LEGAL_FORM = re.compile(r"\bs\.?\s?r\.?\s?o\b|spol\.|\ba\.\s?s\.|družstvo|\bv\.\s?o\.\s?s|\bk\.\s?s\.", re.I)
# main activities outside farming (butchers, coffee, sweets, bread, trade). The shops of such companies fit the map only when the
# company or the shop says that it sells a farm's food; scripts/build_seed.py treats butchers from OpenStreetMap the same way
OTHER_TRADE = re.compile(r"mäs|kávy|kakaa|chleba|potravinársk|obchod", re.I)
OWN_FOOD = re.compile(r"farm|agro|roľníc|poľnohosp|druž|salaš|mlie|milk|syr|vajc|vajec|vajíč|hydin|z dvora|ovoc|zelenin|\bmed|včel", re.I)


def text(piece):
    """Plain text of a piece of a page."""
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", piece))).strip()


def establishments(page):
    """The registered establishments on a company's page."""
    rows = []
    for row in re.findall(r"<tr>.*?</tr>", page, flags=re.S):
        cells = re.findall(r"<td.*?</td>", row, flags=re.S)
        pid = re.search(r"pid=(\d+)", row)
        if pid and len(cells) >= 4:
            name, street, obec, okres = (text(c) for c in cells[:4])
            rows.append({"pid": pid.group(1), "name": name, "street": street, "obec": obec, "okres": okres})
    return rows


def last_visit(page):
    """The day of the newest inspection on an establishment's page, empty when there was none."""
    main = re.search(r"<main.*?</main>", page, flags=re.S)
    return max(re.findall(r"\b20\d\d-\d\d-\d\d\b", main.group(0) if main else ""), default="")


def month(page):
    """All inspections of the current month, without their results."""
    found = re.search(r"var data=(\[.*?\]);var tableSelector", page, flags=re.S)
    return [{"pid": re.search(r"pid=(\d+)", r["prevadzka_link"]).group(1), "name": text(r["prevadzka_link"]), "street": r["ulica"],
             "obec": r["obec"], "company": r["subjekt"], "ico": r["ico"], "date": r["datum_kontroly"]}
            for r in json.loads(found.group(1) if found else "[]")]


def sells(name):
    """What an establishment is for shoppers, judged by its name: "vending", "shop" or nothing."""
    if NOT_FOR_SHOPPERS.search(name):
        return ""
    if re.search(r"automat|mliekomat", name, re.I):
        return "vending"
    if NO_FIXED_PLACE.search(name):
        return ""
    if re.search(r"predaj|obchod|špajz|stánok|vinotéka|z dvora|farmársk|maloobch", name, re.I):
        return "shop"
    return ""


def is_company(name):
    """Companies and cooperatives say their legal form in their name; private persons, whom we never list, do not."""
    return bool(LEGAL_FORM.search(name))


def fits(nace, company, name):
    """Does an establishment fit the map, judged by the main activity and the name of its company and by its own name?"""
    return not OTHER_TRADE.search(nace) or bool(OWN_FOOD.search(f"{company} {name}"))


def worth_asking(row):
    """Is this row of the inventory a company or cooperative that may sell its own food? Private persons never are."""
    if not row["ico"] or row["is_person"] == "True":
        return False
    if row["source"] == "organic_eu":
        return row["consumer_relevant"] == "True"
    return bool(FARMING.search(row["nace"]) or (re.search(r"družstvo", row["name"], re.I) and FARM_NAME.search(row["name"])))


def get(address):
    """One page of the register; tries again after a pause when the site does not answer."""
    for wait in (10, 40, 0):
        try:
            with urllib.request.urlopen(urllib.request.Request(SITE + address, headers=HEADERS), timeout=60) as answer:
                return answer.read().decode("utf-8", errors="replace")
        except OSError as problem:
            if not wait:
                raise SystemExit(f"the register does not answer ({problem}); run the same command later, it continues where it stopped") from problem
            time.sleep(wait)


def load(name):
    """A saved part of the register; an empty one when it does not exist yet."""
    file = RAW / name
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}


def save(name, data):
    """Write a part of the register so that a stopped run loses nothing."""
    RAW.mkdir(parents=True, exist_ok=True)
    new = RAW / (name + ".new")
    new.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
    new.replace(RAW / name)


def ask(name, todo, question):
    """Ask one question after another, with a pause, and save every 25 answers."""
    known = load(name)
    todo = [x for x in todo if x not in known]
    print(f"{name}: {len(known)} known, {len(todo)} to ask", flush=True)
    for i, x in enumerate(todo, 1):
        known[x] = question(x)
        if i % 25 == 0 or i == len(todo):
            save(name, known)
            print(f"{i}/{len(todo)}", flush=True)
        time.sleep(PAUSE)
    return known


def order(row):
    """Who is asked first: certified producers, then cooperatives, then dairies and mixed farms, then the rest."""
    if row["source"] == "organic_eu":
        return 0
    if re.search(r"družstvo", row["name"], re.I):
        return 1
    return 2 if re.search(r"mlie|dojn|dobyt|oviec|Zmiešané|hydin|zelenin|hrozn", row["nace"]) else 3


def companies():
    """Ask about every farming and food company of the inventory, and add the companies inspected this month."""
    this_month = month(get("/uradne-kontroly/"))
    save(f"month-{time.strftime('%Y-%m')}.json", this_month)
    with open(ROOT / "data/out/inventory.csv", encoding="utf-8") as f:
        rows = sorted(filter(worth_asking, csv.DictReader(f)), key=order)
    icos = [r["ico"].zfill(8) for r in rows]
    icos[:0] = [r["ico"] for r in this_month if sells(r["name"]) == "vending" or FARM_NAME.search(r["name"] + r["company"])]
    ask("companies.json", dict.fromkeys(icos), lambda ico: establishments(get(f"/prevadzky-za-subjekt/?ico={ico}")))


def known_companies():
    """Name and main activity of every company we may ask about: {number: (name, activity)}. Private persons are not in it."""
    facts = {r["ico"]: (r["company"], "") for file in sorted(RAW.glob("month-*.json")) for r in load(file.name) if is_company(r["company"])}
    with open(ROOT / "data/out/inventory.csv", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["ico"]]
    for r in sorted(rows, key=lambda r: r["nace"] != ""):  # a row with an activity wins over the one without
        facts[r["ico"].zfill(8)] = (r["name"], r["nace"])
    for r in rows:
        if r["is_person"] == "True":
            facts.pop(r["ico"].zfill(8), None)
    return facts


def for_shoppers():
    """The establishments for the map: {pid: establishment with its company and kind}."""
    facts, chosen = known_companies(), {}
    for ico, found in load("companies.json").items():
        company, nace = facts.get(ico, ("", ""))
        for e in found if company else []:
            if sells(e["name"]) and fits(nace, company, e["name"]):
                chosen[e["pid"]] = {**e, "ico": ico, "company": company, "kind": sells(e["name"])}
    return chosen


def visits():
    """Ask for the last inspection of every establishment that sells to people."""
    ask("visits.json", for_shoppers(), lambda pid: last_visit(get(f"/uradne-kontroly-v-prevadzke/?pid={pid}")))


def write_list():
    """The establishments for shoppers with their company and last inspection, newest first, to be read by a person."""
    seen = load("visits.json")
    rows = [{**e, "last_visit": seen.get(pid, "")} for pid, e in for_shoppers().items()]
    rows.sort(key=lambda r: (r["kind"], r["last_visit"]), reverse=True)
    with open(ROOT / "data/out/food_register.csv", "w", newline="", encoding="utf-8") as f:
        out = csv.DictWriter(f, ["kind", "last_visit", "name", "street", "obec", "okres", "company", "ico", "pid"])
        out.writeheader()
        out.writerows(rows)
    print(len(rows), "establishments;", collections.Counter((r["kind"], r["last_visit"][:4]) for r in rows).most_common(12))


def shown(rows):
    """The register's places among the rows of one of our lists, as (the register's number, row)."""
    for r in rows:
        if r["id"].startswith("svps-"):
            yield r["id"].removeprefix("svps-"), r
        elif r.get("status") == "registered":
            yield r["pid"], r


def years_ago(n):
    """The day n years ago, written like 2024-12-26."""
    return f"{int(time.strftime('%Y')) - n}{time.strftime('-%m-%d')}"


def renew():
    """Ask for newer inspections of the places we show and write them into our lists. Lines with "!" are for a person to look at:
    scripts/refresh.py shows them. Nothing leaves the map by itself."""
    lists = []
    for name in OUR_LISTS:
        with open(ROOT / name, encoding="utf-8") as f:
            reader = csv.DictReader(f)
            lists.append((ROOT / name, reader.fieldnames, list(reader)))
    companies, newer, places = {}, 0, [(pid, r) for _, _, rows in lists for pid, r in shown(rows)]
    try:
        for pid, r in places:
            page = r.get("source_url") or r["source"]
            if page not in companies:
                companies[page] = {e["pid"] for e in establishments(get(page.removeprefix(SITE)))}
                time.sleep(PAUSE)
            if pid not in companies[page]:
                print(f"! the register no longer has {r['name']} ({r['id']}); does it still exist? {page}")
                continue
            day = last_visit(get(f"/uradne-kontroly-v-prevadzke/?pid={pid}"))
            time.sleep(PAUSE)
            if day > r["seen"]:
                r["seen"], newer = day, newer + 1
            if r["seen"] < years_ago(2):
                print(f"! no inspection since {r['seen']}: {r['name']} ({r['id']}); does it still exist?")
    except SystemExit as silence:  # get() gives up; the refresh goes on with the dates we have
        print(f"! {silence}")
    for file, fields, rows in lists:
        with open(file, "w", newline="", encoding="utf-8") as f:
            out = csv.DictWriter(f, fields)
            out.writeheader()
            out.writerows(rows)
    print(f"{len(places)} places from the register, {newer} with a newer inspection")


if __name__ == "__main__":
    {"companies": companies, "visits": visits, "list": write_list, "renew": renew}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
