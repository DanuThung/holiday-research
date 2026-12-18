"""Shared overlay format (GeoJSON) and its KML export for Google My Maps.

An overlay is a GeoJSON FeatureCollection with a top-level "name" and "data_as_of" date.
Every feature has the properties name, overlay, source_url, description; overlays add their own.

Usage: python scrapers/overlay.py overlays/X.geojson FOLDER_PROPERTY > overlays/X.kml
FOLDER_PROPERTY picks the KML folder (My Maps layer) per feature, e.g. department or category.
"""
import json
import sys
from xml.sax.saxutils import escape


def collection(name, features, as_of):
    return {"type": "FeatureCollection", "name": name, "data_as_of": as_of, "features": features}


def feature(lng, lat, **props):
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lng, lat]}, "properties": props}


def kml(geo, folder):
    groups = {}
    for f in geo["features"]:
        groups.setdefault(f["properties"][folder], []).append(f)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
           f"<name>{escape(geo['name'])}</name>"]
    for group, items in groups.items():
        out.append(f"<Folder><name>{escape(group)}</name>")
        for f in items:
            p = f["properties"]
            lng, lat = f["geometry"]["coordinates"]
            desc = p["description"].replace("\n", "<br>") + "<br><br>"
            if p.get("types"):
                desc += f'Type: {", ".join(p["types"])}<br>'
            if p.get("category"):
                desc += f'Category: {p["category"]}<br>'
            if p.get("products"):
                desc += f'Products: {", ".join(p["products"])}<br>'
            if p.get("dietary_fit"):
                desc += f'Dietary fit: {p["dietary_fit"]}<br>'
            if "days" in p:  # market: unknown values shown as such
                desc += (f'Days: {", ".join(p["days"] or ["unknown"])}<br>'
                         f'Hours: {p["hours"] or "unknown"}<br>Season: {p["season"] or "unknown"}<br>')
            if p.get("speciality"):
                desc += f'Speciality: {p["speciality"]}<br>'
            desc += f'<a href="{p["source_url"]}">{p["source_url"]}</a>'
            out.append(f'<Placemark><name>{escape(p["name"])}</name>'
                       f"<description><![CDATA[{desc}]]></description>"
                       f"<Point><coordinates>{lng},{lat},0</coordinates></Point></Placemark>")
        out.append("</Folder>")
    out.append("</Document></kml>")
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with open(sys.argv[1], encoding="utf-8") as fh:
        geo = json.load(fh)
    sys.stdout.reconfigure(encoding="utf-8")
    print(kml(geo, sys.argv[2]))
