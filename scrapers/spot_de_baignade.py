"""Scrape swimming spots from spot-de-baignade.fr into a KML overlay for Google My Maps.

Spots are WooCommerce products; departments are product categories (slug = department slug).
Coordinates are not in the REST API, so each spot page is fetched for its Google Maps link.

Usage: python scrapers/spot_de_baignade.py lot tarn-et-garonne > overlays/swimming-lot-tarn-et-garonne.kml
"""
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from xml.sax.saxutils import escape

API = "https://www.spot-de-baignade.fr/wp-json/wp/v2"
UA = {"User-Agent": "holiday-research-scraper/0.1"}
COORDS = re.compile(r"google\.com/maps\?q=(-?\d+\.\d+),(-?\d+\.\d+)")
# Source-data typos, fixed by hand. Site shows q=44739,1.3705 (missing decimal; Lamothe-Capdeville is ~44.07N).
OVERRIDES = {"https://www.spot-de-baignade.fr/plage-dardus/": ("44.0739", "1.3705")}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return r.read().decode("utf-8")


def api(path, **params):
    return json.loads(get(f"{API}/{path}?{urllib.parse.urlencode(params)}"))


def text(rendered):
    return html.unescape(re.sub(r"<[^>]+>", "", rendered)).strip()


def spots(dept_slug, tags):
    cat = api("product_cat", slug=dept_slug)
    if not cat:
        sys.exit(f"unknown department slug: {dept_slug}")
    cat = cat[0]
    # ponytail: single page of 100, paginate if a department ever exceeds that
    products = api("product", product_cat=cat["id"], per_page=100,
                   _fields="title,link,excerpt,product_tag")
    for p in products:
        m = OVERRIDES.get(p["link"])
        if not m:
            found = COORDS.search(get(p["link"]))
            m = found and found.groups()
        if not m:
            print(f"WARN no coordinates: {p['link']}", file=sys.stderr)
            continue
        time.sleep(0.5)  # be polite
        yield {
            "name": text(p["title"]["rendered"]),
            "url": p["link"],
            "desc": text(p["excerpt"]["rendered"]),
            "types": [tags[t] for t in p["product_tag"] if t in tags],
            "lat": float(m[0]), "lng": float(m[1]),
            "dept": cat["name"].removeprefix("Baignade "),
        }


def kml(title, by_dept):
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
           f"<name>{escape(title)}</name>"]
    for dept, items in by_dept.items():
        out.append(f"<Folder><name>{escape(dept)}</name>")
        for s in items:
            desc = f'{s["desc"]}<br><br>Type: {", ".join(s["types"])}<br><a href="{s["url"]}">{s["url"]}</a>'
            out.append(f'<Placemark><name>{escape(s["name"])}</name>'
                       f"<description><![CDATA[{desc}]]></description>"
                       f'<Point><coordinates>{s["lng"]},{s["lat"]},0</coordinates></Point></Placemark>')
        out.append("</Folder>")
    out.append("</Document></kml>")
    return "\n".join(out)


if __name__ == "__main__":
    depts = sys.argv[1:] or sys.exit(__doc__)
    tags = {t["id"]: t["name"] for t in api("product_tag", per_page=100, _fields="id,name")}
    by_dept = {}
    for d in depts:
        items = list(spots(d, tags))
        by_dept[items[0]["dept"] if items else d] = items
        print(f"{d}: {len(items)} spots", file=sys.stderr)
    sys.stdout.reconfigure(encoding="utf-8")
    print(kml("Swimming spots – " + ", ".join(by_dept), by_dept))
