"""Overlay build test: run the build on saved source pages, check the GeoJSON and KML it produces.

Stdlib only, no framework. Run: python tests/test_overlay_build.py
Fixtures map URL -> saved response body. Spot pages are trimmed to their Google Maps link,
and the Brousses page is blanked to stand in for a spot without coordinates.
Tarn-et-Garonne producer pages are trimmed to their JSON-LD, description and "Produits" list;
Domaine de Montels has its coordinates removed. gastro_classifications.json is a small classifications file.
"""
import contextlib
import io
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "scrapers"))
import overlay  # noqa: E402
import gastro  # noqa: E402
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


def test_gastro_overlay():
    pages = fixture("tarn_et_garonne.json")
    log = io.StringIO()
    with contextlib.redirect_stderr(log):
        geo = gastro.build(get=pages.__getitem__, classifications=fixture("gastro_classifications.json"),
                           as_of="2026-12-18")
    log = log.getvalue()
    assert geo["type"] == "FeatureCollection"
    assert geo["data_as_of"] == "2026-12-18"
    by_name = {f["properties"]["name"]: f for f in geo["features"]}

    # Both listing pages are read; no coordinates -> skipped, non-food -> excluded.
    assert "Domaine de Montels" not in by_name
    assert "Les Rosiers de Richard" not in by_name
    assert len(by_name) == 8

    f = by_name["La Ferme Pezetis"]
    assert f["geometry"] == {"type": "Point", "coordinates": [0.952155, 43.971885]}
    p = f["properties"]
    assert p["overlay"] == "gastro"
    assert p["source_url"] == "https://www.tourisme-tarnetgaronne.fr/producteur/la-ferme-pezetis/"
    assert p["description"].startswith("Ferme de Pezetis – Le goût du terroir")
    assert p["category"] == "Duck & foie gras"
    assert p["products"] == ["foie gras", "duck", "duck confit"]
    assert p["dietary_fit"] == "meat_fish"
    assert p["speciality"] is None

    # Category and dietary fit per place; fit derived from products (any plant-only food -> vegan,
    # else any meat- and fish-free food -> vegetarian, else meat_fish; drinks only -> none).
    fits = {n: (f["properties"]["category"], f["properties"]["dietary_fit"]) for n, f in by_name.items()}
    assert fits == {
        "Domaine de Thermes": ("Wine", None),
        "Brasserie Oc'Ale": ("Beer, cider & spirits", None),
        "La Ferme Pezetis": ("Duck & foie gras", "meat_fish"),
        "Ferme de la Garière": ("Fruit & vegetables", "vegan"),
        "Ferme de Peyret": ("Cheese & dairy", "vegetarian"),
        "Domaine de Tabory": ("Farm shop", "vegan"),
        "Ferme des Jumeaux": ("unclassified", None),
        "La Chèvre de Mathilde": ("unclassified", None),
    }
    assert by_name["Domaine de Thermes"]["properties"]["speciality"] == "Brulhois AOP"

    # Unclassified: no classification, or the description changed since (stale hash). Reported, never dropped.
    assert "unclassified: https://www.tourisme-tarnetgaronne.fr/producteur/ferme-des-jumeaux/" in log
    assert "unclassified: https://www.tourisme-tarnetgaronne.fr/producteur/la-chevre-de-mathilde/" in log
    assert "domaine-de-tabory" not in log

    # KML: one folder (My Maps layer) per category; pin lists category, products, dietary fit.
    root = ET.fromstring(overlay.kml(geo, folder="category"))
    folders = {x.findtext(f"{KML}name"): x for x in root.findall(f"{KML}Document/{KML}Folder")}
    assert sorted(folders) == sorted(["Wine", "Beer, cider & spirits", "Duck & foie gras", "Fruit & vegetables",
                                      "Cheese & dairy", "Farm shop", "unclassified"])
    pin = folders["Duck & foie gras"].find(f"{KML}Placemark")
    desc = pin.findtext(f"{KML}description")
    assert "Products: foie gras, duck, duck confit" in desc
    assert "Dietary fit: meat_fish" in desc


def test_classification_is_reused():
    # Rerun with no source changes: every classified place matches its hash, nothing to reclassify.
    pages = fixture("tarn_et_garonne.json")
    classes = fixture("gastro_classifications.json")
    first = gastro.build(get=pages.__getitem__, classifications=classes, as_of="2026-12-18")
    log = io.StringIO()
    with contextlib.redirect_stderr(log):
        again = gastro.build(get=pages.__getitem__, classifications=classes, as_of="2026-12-18")
    assert again == first
    assert log.getvalue().count("unclassified:") == 2


if __name__ == "__main__":
    test_swimming_overlay()
    test_gastro_overlay()
    test_classification_is_reused()
    print("ok")
