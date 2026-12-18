"""Overlay build test: run the build on saved source pages, check the GeoJSON and KML it produces.

Stdlib only, no framework. Run: python tests/test_overlay_build.py
Fixtures map URL -> saved response body. Spot pages are trimmed to their Google Maps link,
and the Brousses page is blanked to stand in for a spot without coordinates.
"""
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "scrapers"))
import overlay  # noqa: E402
import spot_de_baignade  # noqa: E402

KML = "{http://www.opengis.net/kml/2.2}"


def fixture(name):
    return json.loads((HERE / "fixtures" / name).read_text(encoding="utf-8"))


def test_swimming_overlay():
    pages = fixture("spot_de_baignade.json")
    geo = spot_de_baignade.build(["tarn-et-garonne"], get=pages.__getitem__, as_of="2026-12-18")

    # Shared format: a FeatureCollection with a "data as of" date.
    assert geo["type"] == "FeatureCollection"
    assert geo["data_as_of"] == "2026-12-18"
    by_name = {f["properties"]["name"]: f for f in geo["features"]}

    # Spot without coordinates is skipped, the other 8 are kept.
    assert "Brousses" not in by_name
    assert len(by_name) == 8

    f = by_name["Féneyrols"]
    assert f["geometry"] == {"type": "Point", "coordinates": [1.8127, 44.1342]}
    p = f["properties"]
    assert p["overlay"] == "swimming"
    assert p["source_url"] == "https://www.spot-de-baignade.fr/feneyrols/"
    assert p["description"].startswith("À Féneyrols, profitez d’une baignade")
    assert p["department"] == "Tarn-et-Garonne"
    assert p["types"] == ["Rivière", "Source chaude"]

    # Manual correction: the source page says q=44739,1.3705.
    assert by_name["Plage d’Ardus"]["geometry"]["coordinates"] == [1.3705, 44.0739]

    # KML: one folder per department, pin details as before.
    root = ET.fromstring(overlay.kml(geo, folder="department"))
    folders = root.findall(f"{KML}Document/{KML}Folder")
    assert [x.findtext(f"{KML}name") for x in folders] == ["Tarn-et-Garonne"]
    pins = {pm.findtext(f"{KML}name"): pm for pm in folders[0].findall(f"{KML}Placemark")}
    assert len(pins) == 8
    pin = pins["Féneyrols"]
    assert pin.findtext(f"{KML}Point/{KML}coordinates") == "1.8127,44.1342,0"
    desc = pin.findtext(f"{KML}description")
    assert "Type: Rivière, Source chaude" in desc
    assert '<a href="https://www.spot-de-baignade.fr/feneyrols/">' in desc


if __name__ == "__main__":
    test_swimming_overlay()
    print("ok")
