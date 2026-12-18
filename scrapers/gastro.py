"""Build the gastro overlay (see overlay.py and GLOSSARY.md) from tourism listings plus committed classifications.

Pipeline: each source yields place records {source_url, name, lng, lat, description, hints}; records of the same
place (same normalised name, within MERGE_METRES) are merged, keeping the first; each record is then
looked up in the classifications file, which Claude fills in a Claude Code session (no API script):

    {"<source_url>": {"name": "<for humans>", "hash": "<place_hash>", "category": "<one of CATEGORIES or 'excluded'>",
                      "products": ["<keys of PRODUCTS>"], "speciality": "<text>" or null}}

`hash` covers the description and hints, so only new or changed places need (re)classifying. Places with no
matching entry, or classified "unclassified" (no usable product description), get category "unclassified" and are
listed on stderr; they are never dropped.
Dietary fit is derived from the products here, never classified by hand.
Market records also carry {"market": {days, hours, season}}, each None when the source doesn't give it; a season
bound the source doesn't give is "unknown".

Usage: python scrapers/gastro.py > overlays/gastro-lot-tarn-et-garonne.geojson
       python scrapers/overlay.py overlays/gastro-lot-tarn-et-garonne.geojson category > overlays/gastro-lot-tarn-et-garonne.kml
"""
import datetime
import hashlib
import html
import json
import math
import re
import sys
import unicodedata
import urllib.parse
from pathlib import Path

import overlay

CLASSIFICATIONS = Path(__file__).parent.parent / "data" / "gastro-classifications.json"

CATEGORIES = ["Wine", "Beer, cider & spirits", "Cheese & dairy", "Meat, poultry & fish", "Duck & foie gras",
              "Fruit & vegetables", "Truffles, saffron & fine pantry", "Bread, flour & sweets", "Farm shop", "Market"]

# Product vocabulary -> what it means for dietary fit. Classifications may only use these products;
# extend the list when a place sells something new.
DRINK, VEGAN, VEGETARIAN, MEAT_FISH = "drink", "vegan", "vegetarian", "meat_fish"
PRODUCTS = {
    # drinks
    "wine": DRINK, "sweet wine": DRINK, "sparkling wine": DRINK, "beer": DRINK, "cider": DRINK,
    "spirits": DRINK, "liqueur": DRINK, "aperitif": DRINK, "fruit juice": DRINK, "grape juice": DRINK,
    "lemonade": DRINK, "herbal tea": DRINK, "syrup": DRINK, "mead": DRINK,
    # plant-only food
    "fruit": VEGAN, "vegetables": VEGAN, "melon": VEGAN, "table grapes": VEGAN, "chasselas grapes": VEGAN,
    "plums": VEGAN, "prunes": VEGAN, "apples": VEGAN, "pears": VEGAN, "cherries": VEGAN, "apricots": VEGAN,
    "peaches": VEGAN, "kiwis": VEGAN, "berries": VEGAN, "figs": VEGAN, "strawberries": VEGAN, "dried fruit": VEGAN,
    "walnuts": VEGAN, "hazelnuts": VEGAN, "almonds": VEGAN, "chestnuts": VEGAN, "garlic": VEGAN, "onions": VEGAN,
    "shallots": VEGAN, "asparagus": VEGAN, "mushrooms": VEGAN, "pulses": VEGAN, "potatoes": VEGAN,
    "aromatic herbs": VEGAN, "jam": VEGAN, "fruit preserves": VEGAN, "vegetable preserves": VEGAN,
    "oil": VEGAN, "walnut oil": VEGAN, "olive oil": VEGAN, "vinegar": VEGAN, "saffron": VEGAN, "spices": VEGAN,
    "condiments": VEGAN, "truffles": VEGAN, "lavender": VEGAN, "spirulina": VEGAN, "flour": VEGAN,
    "cereals": VEGAN, "bread": VEGAN, "dried pasta": VEGAN, "seedlings": VEGAN, "chocolate": VEGAN,
    "edible flowers": VEGAN, "sorbet": VEGAN,
    # meat- and fish-free food
    "cheese": VEGETARIAN, "goat cheese": VEGETARIAN, "sheep cheese": VEGETARIAN, "milk": VEGETARIAN,
    "yoghurt": VEGETARIAN, "cream desserts": VEGETARIAN, "butter": VEGETARIAN, "ice cream": VEGETARIAN,
    "eggs": VEGETARIAN, "honey": VEGETARIAN, "bee products": VEGETARIAN, "biscuits": VEGETARIAN,
    "pastries": VEGETARIAN, "confectionery": VEGETARIAN, "fresh pasta": VEGETARIAN,
    # meat and fish
    "meat": MEAT_FISH, "beef": MEAT_FISH, "veal": MEAT_FISH, "lamb": MEAT_FISH, "pork": MEAT_FISH, "charcuterie": MEAT_FISH,
    "poultry": MEAT_FISH, "chicken": MEAT_FISH, "guinea fowl": MEAT_FISH, "turkey": MEAT_FISH,
    "goose": MEAT_FISH, "duck": MEAT_FISH, "duck confit": MEAT_FISH, "foie gras": MEAT_FISH,
    "rabbit": MEAT_FISH, "game": MEAT_FISH, "fish": MEAT_FISH, "oysters": MEAT_FISH, "snails": MEAT_FISH, "meat preserves": MEAT_FISH,
}


def dietary_fit(products):
    """Best option among the food products; None if the place sells only drinks."""
    kinds = {PRODUCTS[p] for p in products}
    return next((k for k in (VEGAN, VEGETARIAN, MEAT_FISH) if k in kinds), None)


def place_hash(record):
    text = record["description"] + "\n" + "\n".join(record["hints"])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def clean(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def record(url, name, lng, lat, description, hints=(), **extra):
    """A place record as the sources yield it (see module docstring)."""
    return {"source_url": url, "name": clean(name), "lng": float(lng), "lat": float(lat),
            "description": description, "hints": list(hints), **extra}


TG = "https://www.tourisme-tarnetgaronne.fr"


def tg_links(get, listing, link_path):
    """Detail-page links from every page of a Tarn-et-Garonne listing."""
    first = get(f"{TG}/deguster/{listing}/")
    last = max(map(int, re.findall(rf"/{listing}/page/(\d+)/", first)), default=1)
    pages = [first] + [get(f"{TG}/deguster/{listing}/page/{n}/") for n in range(2, last + 1)]
    return dict.fromkeys(u for p in pages for u in re.findall(rf'href="({TG}/{link_path}/[^"/]+/)"', p))


def tg_page(get, url, ld_type):
    """(page, JSON-LD of `ld_type`) or None, with a warning, when the page has none."""
    page = get(url)
    ld = re.search(r'<script type="application/ld\+json">'
                   rf'(\{{"@context":"https://schema.org","@type":"{ld_type}".*?)</script>', page, re.S)
    if not ld:
        print(f"WARN no JSON-LD: {url}", file=sys.stderr)
        return None
    return page, json.loads(ld.group(1))


def tg_description(page):
    return "\n\n".join(clean(p) for p in re.findall(r'data-element="wpet-text">(.*?)</p>', page, re.S))


def tarn_et_garonne(get):
    """Producer records from the Tarn-et-Garonne tourism listing; hints are its "Produits" types."""
    records = []
    for url in tg_links(get, "nos-producteurs", "producteur"):
        if not (found := tg_page(get, url, "LocalBusiness")):
            continue
        page, ld = found
        geo = ld.get("geo")
        if not geo:
            print(f"WARN no coordinates: {url}", file=sys.stderr)
            continue
        produits = page.find('<h3 class="h4">Produits</h3>')
        hints = re.findall(r"<li[^>]*>(.*?)</li>", page[produits:page.find("</ul>", produits)]) if produits >= 0 else []
        records.append(record(url, ld["name"], geo["longitude"], geo["latitude"], tg_description(page),
                              map(clean, hints)))
    print(f"tarn-et-garonne: {len(records)} producers", file=sys.stderr)
    return records


OC = "https://www.tourisme-occitanie.com"
DEPARTMENTS = ["46", "82"]


def occitanie(get):
    """Producer records from the Occitanie regional listing ("dégustation" fiches) for DEPARTMENTS; no hints."""
    records = []
    for dept in DEPARTMENTS:
        listing = get(f"{OC}/loisirs/local-et-gourmand/agritourisme-en-occitanie/les-producteurs/"
                      f"?id1%5Bdepartement%5D=D{dept}")
        paths = re.findall(r'"url":"(\\/fr\\/fiche\\/degustation\\/[^"]+)"', listing)
        for url in dict.fromkeys(OC + urllib.parse.quote(json.loads(f'"{p}"')) for p in paths):
            try:
                page = get(url)
            except OSError as e:  # e.g. one fiche whose URL has a zero-width space redirects in a loop
                print(f"WARN {e}: {url}", file=sys.stderr)
                continue
            coords = re.search(r"google\.com/maps/dir//(-?[\d.]+),(-?[\d.]+)", page)
            if not coords:
                print(f"WARN no coordinates: {url}", file=sys.stderr)
                continue
            about = page[page.find("<!--chapo-->"):page.find("<!--labels-->")]
            records.append(record(
                url, re.search(r'<h1 class="title-font">(.*?)(?:<span|</h1>)', page, re.S).group(1),
                coords.group(2), coords.group(1),
                "\n\n".join(filter(None, (clean(p) for p in re.findall(r"<p>(.*?)</p>", about, re.S))))))
        print(f"occitanie {dept}: {len(records)} producers so far", file=sys.stderr)
    return records


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
FR_WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]
FR_MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
             "novembre", "décembre"]


def market(schedule, start, end):
    """Market properties from {weekday index: hours or None} and the first/last date it runs (None: unknown).
    Any of days, hours, season is None when the source doesn't give it; so is an unknown season bound."""
    days = sorted(schedule)
    known = {d: h for d, h in schedule.items() if h}
    if len(set(known.values())) == 1 and len(known) == len(days):
        hours = next(iter(known.values()))
    else:
        hours = ", ".join(f"{WEEKDAYS[d]} {h}" for d, h in sorted(known.items())) or None
    if start and end and end - start >= datetime.timedelta(days=364):
        season = "all year"
    elif start or end:
        season = " – ".join(dict.fromkeys(f"{d.day} {MONTHS[d.month - 1]}" if d else "unknown" for d in (start, end)))
    else:
        season = None
    return {"days": [WEEKDAYS[d] for d in days] or None, "hours": hours, "season": season}


def tarn_et_garonne_markets(get):
    """Market records from the Tarn-et-Garonne tourism listing; its hours table repeats every year."""
    records = []
    for url in tg_links(get, "nos-marches", "fete-manifestation"):
        if not (found := tg_page(get, url, "Event")):
            continue
        page, ld = found
        geo = re.search(r'"coordinates":\{"latitude":"([\d.-]+)","longitude":"([\d.-]+)"\}', page)
        if not geo:
            print(f"WARN no coordinates: {url}", file=sys.stderr)
            continue
        hours = page[page.find('id="toutes-les-dates-et-horaires"'):]
        schedule, start, end = {}, None, None
        for d1, m1, d2, m2, rows in re.findall(
                r"Horaires d&#039;ouverture du (\d+)(?:er)? (\S+) (?:\d{4} )?au (\d+)(?:er)? (\S+)(.*?)</table>", hours, re.S):
            # ponytail: one period per market in practice; with several, the last one sets the season.
            start = datetime.date(2001, FR_MONTHS.index(html.unescape(m1)) + 1, int(d1))
            end = datetime.date(2001, FR_MONTHS.index(html.unescape(m2)) + 1, int(d2))
            if end < start:
                end = end.replace(year=2002)
            for day, text in re.findall(r'<th scope="row"[^>]*>(\w+)</th><td[^>]*>(.*?)</td>', rows):
                # "Ouvert de 08h à 12h30", "Ouvre à 16h" or just "Ouvert"
                times = [f"{int(h):02}:{m or '00'}" for h, m in re.findall(r"(\d+)h(\d*)", clean(text))]
                schedule[FR_WEEKDAYS.index(day.lower())] = \
                    "–".join(times) if len(times) == 2 else f"from {times[0]}" if times else None
        records.append(record(url, ld["name"], geo[2], geo[1], tg_description(page),
                              market=market(schedule, start, end)))
    print(f"tarn-et-garonne: {len(records)} markets", file=sys.stderr)
    return records


LOT = "https://www.tourisme-lot.com"
EDGE = datetime.timedelta(days=7)


def lot_markets(get):
    """Market records from the Lot tourism agenda. Its opening periods are dated, within a listing window of about
    a year from today: a weekly market listed for 364 days or more runs all year; otherwise a first or last date
    within a week of the window's edge says only where the listing stops, so that season bound is unknown."""
    listing = f"{LOT}/agenda/marches/"
    pages = [get(listing)]
    while f"?listpage={len(pages) + 1}" in pages[-1]:  # each page links the next; past the last is a 404
        pages.append(get(f"{listing}?listpage={len(pages) + 1}"))
    links = dict.fromkeys(u for p in pages for u in re.findall(rf'href="({LOT}/offres/[^"/]+/)"', p))
    decode = json.JSONDecoder().raw_decode
    records, spans = [], []
    for url in links:
        page = get(url)
        ld = decode(page, page.index('"microDataJSON":') + len('"microDataJSON":'))[0]
        geo = ld.get("location", {}).get("geo")
        if not geo:
            print(f"WARN no coordinates: {url}", file=sys.stderr)
            continue
        i = page.find('"openingPeriods":')
        periods = decode(page, i + len('"openingPeriods":'))[0]["periods"] if i >= 0 else []
        # Weekly periods give the days; one-off dates (often holiday shifts) only when there is no weekly period.
        # The season spans all periods.
        weekly = [p for p in periods if not p["_isOneDay"]]
        hours = {}  # several periods may cover the same weekday: keep all their hours
        for p in weekly or periods:
            for d in p["_formated_days"]:
                hours.setdefault((int(d["day"][-2:]) - 2) % 7, set()).update(  # 09.02.01 is Sunday
                    f'{s["startTime"][:5]}–{s["endTime"][:5]}' for s in d["schedules"])
        schedule = {d: ", ".join(sorted(h)) or None for d, h in hours.items()}
        dates = [datetime.date.fromisoformat(p[k]) for p in periods for k in ("_startDate", "_endDate")]
        spans.append((min(dates, default=None), max(dates, default=None), bool(weekly)))
        records.append(record(url, ld["name"], geo["longitude"], geo["latitude"], "\n\n".join(filter(None, map(
            clean, re.findall(r"<p>(.*?)</p>", re.search(r'<div class="description">(.*?)</div>', page, re.S)[1],
                              re.S)))), market=schedule))
    # ponytail: the window is read off the listing itself (earliest/latest date of any market).
    window_start = min((s for s, _, _ in spans if s), default=None)
    window_end = max((e for _, e, _ in spans if e), default=None)
    for r, (start, end, weekly) in zip(records, spans):
        if not (weekly and start and end - start >= datetime.timedelta(days=364)):
            start = start if start and start >= window_start + EDGE else None
            end = end if end and end <= window_end - EDGE else None
        r["market"] = market(r["market"], start, end)
    print(f"lot: {len(records)} markets", file=sys.stderr)
    return records


# Tarn-et-Garonne producers before Occitanie: when a place is in both, its record (with product-type hints) is kept.
SOURCES = [tarn_et_garonne, occitanie, tarn_et_garonne_markets, lot_markets]


MERGE_METRES = 300


def name_key(name):
    """Name for matching duplicates: no accents, case, punctuation or leading article."""
    name = re.sub(r"^(?:les|le|la)\s+|^l['’]", "", name.strip().lower())
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode())


def metres(a, b):
    """Distance between two records; equirectangular, fine at a few hundred metres."""
    dx = math.radians(a["lng"] - b["lng"]) * math.cos(math.radians((a["lat"] + b["lat"]) / 2))
    return 6371000 * math.hypot(dx, math.radians(a["lat"] - b["lat"]))


def merge_duplicates(records):
    kept, by_name = [], {}
    for r in records:
        same = by_name.setdefault(name_key(r["name"]), [])
        twin = next((k for k in same if metres(k, r) <= MERGE_METRES), None)
        if twin:
            print(f"merged: {r['source_url']} into {twin['source_url']}", file=sys.stderr)
            continue
        same.append(r)
        kept.append(r)
    return kept


def build(get=overlay.fetch, classifications=None, as_of=None):
    """Gastro overlay. `get(url) -> str` fetches a page; `classifications` as in the module docstring."""
    if classifications is None:
        classifications = json.loads(CLASSIFICATIONS.read_text(encoding="utf-8"))
    features, unclassified = [], []
    for record in merge_duplicates([r for source in SOURCES for r in source(get)]):
        c = classifications.get(record["source_url"])
        if c and (c["hash"] != place_hash(record) or c["category"] == "unclassified"):
            c = None  # description changed since it was classified, or too vague to classify
        if c and c["category"] == "excluded":
            continue
        if c is None:
            unclassified.append(record)
            c = {"category": "unclassified", "products": [], "speciality": None}
        elif c["category"] not in CATEGORIES or not set(c["products"]) <= PRODUCTS.keys():
            raise ValueError(f"unknown category or product in classification of {record['source_url']}")
        features.append(overlay.feature(
            record["lng"], record["lat"],
            name=record["name"],
            overlay="gastro",
            source_url=record["source_url"],
            description=record["description"],
            category=c["category"],
            products=c["products"],
            dietary_fit=dietary_fit(c["products"]),
            speciality=c["speciality"],
            **record.get("market", {}),
        ))
    for r in unclassified:
        print(f"unclassified: {r['source_url']} {r['name']} hash={place_hash(r)}", file=sys.stderr)
    print(f"gastro: {len(features)} places, {len(unclassified)} unclassified", file=sys.stderr)
    return overlay.collection("Gastro places – Lot, Tarn-et-Garonne", features,
                              as_of or datetime.date.today().isoformat())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(build(), ensure_ascii=False, indent=1))
