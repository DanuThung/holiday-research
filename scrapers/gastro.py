"""Build the gastro overlay (see overlay.py and GLOSSARY.md) from tourism listings plus committed classifications.

Pipeline: each source yields place records {source_url, name, lng, lat, description, hints}; each record is
looked up in the classifications file, which Claude fills in a Claude Code session (no API script):

    {"<source_url>": {"hash": "<place_hash>", "category": "<one of CATEGORIES or 'excluded'>",
                      "products": ["<keys of PRODUCTS>"], "speciality": "<text>" or null}}

`hash` covers the description and hints, so only new or changed places need (re)classifying. Places with no
matching entry get category "unclassified" and are listed on stderr; they are never dropped.
Dietary fit is derived from the products here, never classified by hand.

Usage: python scrapers/gastro.py > overlays/gastro-tarn-et-garonne.geojson
       python scrapers/overlay.py overlays/gastro-tarn-et-garonne.geojson category > overlays/gastro-tarn-et-garonne.kml
"""
import datetime
import hashlib
import html
import json
import re
import sys
from pathlib import Path

import overlay
from spot_de_baignade import fetch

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
    "lemonade": DRINK, "herbal tea": DRINK, "syrup": DRINK, "kombucha": DRINK, "coffee": DRINK,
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
    "pastries": VEGETARIAN, "confectionery": VEGETARIAN, "fresh pasta": VEGETARIAN, "ready meals": VEGETARIAN,
    # meat and fish
    "beef": MEAT_FISH, "veal": MEAT_FISH, "lamb": MEAT_FISH, "pork": MEAT_FISH, "charcuterie": MEAT_FISH,
    "poultry": MEAT_FISH, "chicken": MEAT_FISH, "guinea fowl": MEAT_FISH, "turkey": MEAT_FISH,
    "goose": MEAT_FISH, "duck": MEAT_FISH, "duck confit": MEAT_FISH, "foie gras": MEAT_FISH,
    "rabbit": MEAT_FISH, "game": MEAT_FISH, "fish": MEAT_FISH, "snails": MEAT_FISH, "meat preserves": MEAT_FISH,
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


TG = "https://www.tourisme-tarnetgaronne.fr"


def tarn_et_garonne(get):
    """Producer records from the Tarn-et-Garonne tourism listing; hints are its "Produits" types."""
    listing = f"{TG}/deguster/nos-producteurs/"
    first = get(listing)
    last = max(map(int, re.findall(r"/nos-producteurs/page/(\d+)/", first)), default=1)
    pages = [first] + [get(f"{listing}page/{n}/") for n in range(2, last + 1)]
    links = dict.fromkeys(u for p in pages for u in re.findall(rf'href="({TG}/producteur/[^"/]+/)"', p))
    records = []
    for url in links:
        page = get(url)
        ld = json.loads(re.search(r'<script type="application/ld\+json">'
                                  r'(\{"@context":"https://schema.org","@type":"LocalBusiness".*?)</script>',
                                  page, re.S).group(1))
        geo = ld.get("geo")
        if not geo:
            print(f"WARN no coordinates: {url}", file=sys.stderr)
            continue
        produits = page.find('<h3 class="h4">Produits</h3>')
        hints = re.findall(r"<li[^>]*>(.*?)</li>", page[produits:page.find("</ul>", produits)]) if produits >= 0 else []
        records.append({
            "source_url": url,
            "name": clean(ld["name"]),
            "lng": float(geo["longitude"]),
            "lat": float(geo["latitude"]),
            "description": "\n\n".join(clean(p) for p in re.findall(r'data-element="wpet-text">(.*?)</p>', page, re.S)),
            "hints": [clean(h) for h in hints],
        })
    print(f"tarn-et-garonne: {len(records)} producers", file=sys.stderr)
    return records


# #5 adds the Occitanie source and merges duplicates here; #6 adds markets.
SOURCES = [tarn_et_garonne]


def build(get=fetch, classifications=None, as_of=None):
    """Gastro overlay. `get(url) -> str` fetches a page; `classifications` as in the module docstring."""
    if classifications is None:
        classifications = json.loads(CLASSIFICATIONS.read_text(encoding="utf-8"))
    features, unclassified = [], []
    for record in (r for source in SOURCES for r in source(get)):
        c = classifications.get(record["source_url"])
        if c and c["hash"] != place_hash(record):
            c = None  # description changed since it was classified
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
        ))
    for r in unclassified:
        print(f"unclassified: {r['source_url']} {r['name']} hash={place_hash(r)}", file=sys.stderr)
    print(f"gastro: {len(features)} places, {len(unclassified)} unclassified", file=sys.stderr)
    return overlay.collection("Gastro places – Tarn-et-Garonne", features,
                              as_of or datetime.date.today().isoformat())


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(build(), ensure_ascii=False, indent=1))
