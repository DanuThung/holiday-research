"""Scrape swimming spots from spot-de-baignade.fr into a GeoJSON overlay (see overlay.py).

Spots are WooCommerce products; departments are product categories (slug = department slug).
Coordinates are not in the REST API, so each spot page is fetched for its Google Maps link.

Usage: python scrapers/spot_de_baignade.py lot tarn-et-garonne > overlays/swimming-lot-tarn-et-garonne.geojson
"""
import datetime
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request

import overlay

API = "https://www.spot-de-baignade.fr/wp-json/wp/v2"
UA = {"User-Agent": "holiday-research-scraper/0.1"}
COORDS = re.compile(r"google\.com/maps\?q=(-?\d+\.\d+),(-?\d+\.\d+)")
# Source-data typos, fixed by hand. Site shows q=44739,1.3705 (missing decimal; Lamothe-Capdeville is ~44.07N).
OVERRIDES = {"https://www.spot-de-baignade.fr/plage-dardus/": ("44.0739", "1.3705")}


def fetch(url):
    time.sleep(0.5)  # be polite
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return r.read().decode("utf-8")


def text(rendered):
    return html.unescape(re.sub(r"<[^>]+>", "", rendered)).strip()


def build(dept_slugs, get=fetch, as_of=None):
    """Swimming overlay for the given department slugs. `get(url) -> str` fetches a page."""
    def api(path, **params):
        return json.loads(get(f"{API}/{path}?{urllib.parse.urlencode(params)}"))

    tags = {t["id"]: t["name"] for t in api("product_tag", per_page=100, _fields="id,name")}
    features, depts = [], []
    for slug in dept_slugs:
        cat = api("product_cat", slug=slug)
        if not cat:
            sys.exit(f"unknown department slug: {slug}")
        dept = cat[0]["name"].removeprefix("Baignade ")
        depts.append(dept)
        # ponytail: single page of 100, paginate if a department ever exceeds that
        products = api("product", product_cat=cat[0]["id"], per_page=100,
                       _fields="title,link,excerpt,product_tag")
        for p in products:
            m = OVERRIDES.get(p["link"])
            if not m:
                found = COORDS.search(get(p["link"]))
                m = found and found.groups()
            if not m:
                print(f"WARN no coordinates: {p['link']}", file=sys.stderr)
                continue
            features.append(overlay.feature(
                float(m[1]), float(m[0]),
                name=text(p["title"]["rendered"]),
                overlay="swimming",
                source_url=p["link"],
                description=text(p["excerpt"]["rendered"]),
                department=dept,
                types=[tags[t] for t in p["product_tag"] if t in tags],
            ))
        print(f"{slug}: {sum(f['properties']['department'] == dept for f in features)} spots", file=sys.stderr)
    as_of = as_of or datetime.date.today().isoformat()
    return overlay.collection("Swimming spots – " + ", ".join(depts), features, as_of)


if __name__ == "__main__":
    depts = sys.argv[1:] or sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(build(depts), ensure_ascii=False, indent=1))
