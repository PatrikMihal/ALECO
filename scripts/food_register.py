"""Find farm shops, milk vending machines and sales from the yard in the public register of the food inspectors (ŠVPS SR).

The State Veterinary and Food Administration publishes for every company its registered establishments with their addresses
(https://svps.sk/prevadzky-za-subjekt/?ico=...) and for every establishment the dates of its inspections. A recent inspection is
the best public sign that a vending machine or a farm shop really operates. We ask only about farming and food companies and
cooperatives, never about private persons (sole traders), and we do not keep the results of inspections.

  python3 scripts/food_register.py companies   ask about the companies (one at a time, with a pause; can be stopped and continued)
  python3 scripts/food_register.py visits      ask for the last inspection of the establishments that sell to people
  python3 scripts/food_register.py list        write data/out/food_register.csv, for reading and checking by hand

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
# main activities (NACE names) of companies that may sell their own food to people. Grain farms sell to mills, so they are left out;
# cooperatives with a farm are asked whatever activity they entered
FARMING = re.compile(r"^(Zmiešané hospodárstvo|Chov (?!koní)|Pestovanie (?!obilnín|ryže|plodín na vlákno)|Výroba mliečnych|Výroba hroznového vína|"
                     r"Výroba muštu|Riečna akvakultúra|Spracovanie a konzervovanie (mäsa|hydin|ovocia|zeleniny|zemiakov)|"
                     r"Iné spracovanie a konzervovanie|Spracovanie mäsových)")
FARM_NAME = re.compile(r"roľníck|poľnohosp|agro|\bRD\b|\bPD\b|\bPDP\b|farma|družstvo podielnikov|vinohradn|ovocin|chovate", re.I)
NOT_FOR_SHOPPERS = re.compile(r"kŕm|krm(iv|ív)|osiv|hnojiv|jedáleň|jedáln|reštaur|pohost|hostin|bufet|kávov|nápojov|veľkoobch|bitúnok$|"
                              r"čerpac|penzión|hotel|kantín|kuchyň|kaviareň|bar\b|cukráreň", re.I)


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
    if re.search(r"predaj|obchod|špajz|stánok|vinotéka|z dvora|farmársk|maloobch", name, re.I):
        return "shop"
    return ""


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


def for_shoppers():
    """All establishments that sell to people: {pid: establishment with its company's number and kind}."""
    return {e["pid"]: {**e, "ico": ico, "kind": sells(e["name"])}
            for ico, found in load("companies.json").items() for e in found if sells(e["name"])}


def visits():
    """Ask for the last inspection of every establishment that sells to people."""
    ask("visits.json", for_shoppers(), lambda pid: last_visit(get(f"/uradne-kontroly-v-prevadzke/?pid={pid}")))


def write_list():
    """The establishments for shoppers with their company and last inspection, newest first, to be read by a person."""
    with open(ROOT / "data/out/inventory.csv", encoding="utf-8") as f:
        names = {r["ico"].zfill(8): r["name"] for r in csv.DictReader(f) if r["ico"]}
    seen = load("visits.json")
    rows = [{**e, "company": names.get(e["ico"], ""), "last_visit": seen.get(pid, "")} for pid, e in for_shoppers().items()]
    rows.sort(key=lambda r: (r["kind"], r["last_visit"]), reverse=True)
    with open(ROOT / "data/out/food_register.csv", "w", newline="", encoding="utf-8") as f:
        out = csv.DictWriter(f, ["kind", "last_visit", "name", "street", "obec", "okres", "company", "ico", "pid"])
        out.writeheader()
        out.writerows(rows)
    print(len(rows), "establishments;", collections.Counter((r["kind"], r["last_visit"][:4]) for r in rows).most_common(12))


if __name__ == "__main__":
    {"companies": companies, "visits": visits, "list": write_list}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
