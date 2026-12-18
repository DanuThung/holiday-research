"""Overlay build test: run the build on saved source pages, check the GeoJSON and KML it produces.

Stdlib only, no framework. Run: python tests/test_overlay_build.py
Fixtures map URL -> saved response body. Spot pages are trimmed to their Google Maps link,
and the Brousses page is blanked to stand in for a spot without coordinates.
Tarn-et-Garonne producer pages are trimmed to their JSON-LD, description and "Produits" list;
Domaine de Montels has its coordinates removed. Occitanie listings are trimmed to their result list and fiches
to their name, description and directions link; the Ferme de Peyret fiche is moved ~33 km north to stand in for
a same-named place far away. gastro_classifications.json is a small classifications file.
Market pages (markets.json) are trimmed to their event data, description and opening hours; the Saint-Germain
page has its opening hours removed. market_classifications.json classifies those markets.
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
OC = "https://www.tourisme-occitanie.com"


def fixture(name):
    return json.loads((HERE / "fixtures" / name).read_text(encoding="utf-8"))


def gastro_pages():
    return {**fixture("tarn_et_garonne.json"), **fixture("occitanie.json"), **fixture("markets.json")}


def gastro_classifications():
    return {**fixture("gastro_classifications.json"), **fixture("market_classifications.json")}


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
    pages = gastro_pages()
    log = io.StringIO()
    with contextlib.redirect_stderr(log):
        geo = gastro.build(get=pages.__getitem__, classifications=gastro_classifications(), as_of="2026-12-18")
    log = log.getvalue()
    assert geo["type"] == "FeatureCollection"
    assert geo["data_as_of"] == "2026-12-18"
    producers = [f for f in geo["features"] if f["properties"]["category"] != "Market"]
    by_name = {f["properties"]["name"]: f for f in producers}

    # Both listing pages are read; no coordinates -> skipped, non-food -> excluded.
    assert "Domaine de Montels" not in by_name
    assert "Les Rosiers de Richard" not in by_name
    assert len(producers) == 12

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
    fits = sorted((f["properties"]["name"], f["properties"]["category"], f["properties"]["dietary_fit"])
                  for f in producers)
    assert fits == sorted([
        ("Domaine de Thermes", "Wine", None),
        ("Brasserie Oc'Ale", "Beer, cider & spirits", None),
        ("La Ferme Pezetis", "Duck & foie gras", "meat_fish"),
        ("Ferme de la Garière", "Fruit & vegetables", "vegan"),
        ("Ferme de Peyret", "Cheese & dairy", "vegetarian"),
        ("Domaine de Tabory", "Farm shop", "vegan"),
        ("Ferme des Jumeaux", "unclassified", None),
        ("La Chèvre de Mathilde", "unclassified", None),
        # Occitanie fiches: Lot and Tarn-et-Garonne.
        ("Ferme de la Truffe", "Truffles, saffron & fine pantry", "vegan"),
        ("E.A.R.L. Les quatre saisons", "unclassified", None),
        ("Le Clos Ferrié", "Truffles, saffron & fine pantry", "vegan"),
        ("Ferme de Peyret", "unclassified", None),
    ])
    assert by_name["Domaine de Thermes"]["properties"]["speciality"] == "Brulhois AOP"

    # Unclassified: no classification, or the description changed since (stale hash). Reported, never dropped.
    assert "unclassified: https://www.tourisme-tarnetgaronne.fr/producteur/ferme-des-jumeaux/" in log
    assert "unclassified: https://www.tourisme-tarnetgaronne.fr/producteur/la-chevre-de-mathilde/" in log
    assert "domaine-de-tabory" not in log

    # Lot producer from the Occitanie listing; coordinates from the fiche's directions link.
    f = by_name["Ferme de la Truffe"]
    assert f["geometry"] == {"type": "Point", "coordinates": [1.539083, 44.945026]}
    p = f["properties"]
    assert p["source_url"] == f"{OC}/fr/fiche/degustation/ferme-de-la-truffe-cuzance_TFODEGMIP046V5097XG/"
    assert p["description"].startswith("La ferme de la truffe vous accueille toute l’année")
    assert p["products"] == ["truffles"]
    assert "Ferme des Alix" not in by_name  # listed as heritage, not a dégustation fiche

    # Fiche with no usable product description: classified as unclassified, still reported.
    assert f"unclassified: {OC}/fr/fiche/degustation/earl-les-quatre-saisons-brengues_" in log

    # Same name nearby (Pezetis, a few metres apart) -> one place, the Tarn-et-Garonne one with its hints.
    pezetis = [f for f in geo["features"] if f["properties"]["name"] == "La Ferme Pezetis"]
    assert [f["properties"]["source_url"] for f in pezetis] == [
        "https://www.tourisme-tarnetgaronne.fr/producteur/la-ferme-pezetis/"]
    assert f"merged: {OC}/fr/fiche/degustation/la-ferme-pezetis-lavit_" in log
    # Same name far apart (Peyret, ~33 km) -> two places.
    peyret = [f for f in geo["features"] if f["properties"]["name"] == "Ferme de Peyret"]
    assert len(peyret) == 2

    # KML: one folder (My Maps layer) per category; pin lists category, products, dietary fit.
    root = ET.fromstring(overlay.kml(geo, folder="category"))
    folders = {x.findtext(f"{KML}name"): x for x in root.findall(f"{KML}Document/{KML}Folder")}
    assert sorted(folders) == sorted(["Wine", "Beer, cider & spirits", "Duck & foie gras", "Fruit & vegetables",
                                      "Cheese & dairy", "Farm shop", "Truffles, saffron & fine pantry",
                                      "Market", "unclassified"])
    pin = folders["Duck & foie gras"].find(f"{KML}Placemark")
    desc = pin.findtext(f"{KML}description")
    assert "Products: foie gras, duck, duck confit" in desc
    assert "Dietary fit: meat_fish" in desc


def test_markets():
    pages = gastro_pages()
    with contextlib.redirect_stderr(io.StringIO()):
        geo = gastro.build(get=pages.__getitem__, classifications=gastro_classifications(), as_of="2026-12-18")
    markets = {f["properties"]["name"]: f for f in geo["features"] if f["properties"]["category"] == "Market"}

    # Weekday(s), hours and season as the source gives them; missing values are None (unknown), never guessed.
    # Lot pages give rolling date windows: a weekly market listed for a year or more runs all year.
    expected = {
        # Tarn-et-Garonne (both listing pages)
        "Marché de Moissac": (["Saturday", "Sunday"], "07:00–13:00", "all year"),
        "Marché de Bruniquel": (["Saturday"], "08:00–13:00", "1 June – 28 October"),
        "Le petit marché bio de St Antonin": (["Thursday"], "from 16:00", "all year"),
        "Marché de Monclar de Quercy": (["Thursday"], None, "all year"),
        # Lot (listing pages until one has no markets)
        "Marché à Cahors": (["Wednesday", "Saturday"], "08:00–13:00", "all year"),
        "Marché à Maxou": (["Wednesday"], "18:00–20:00", "14 April – 29 September"),
        "Marché à Lacapelle-Cabanac": (["Monday", "Thursday"], "Monday 17:00–20:00, Thursday 16:30–19:00", "all year"),
        "Marché d'hiver de Payrac": (["Sunday"], "08:00–14:00", "27 December – 30 May"),
        "Marché à Saint-Germain-du-Bel-Air": (None, None, None),
    }
    assert {n: (f["properties"]["days"], f["properties"]["hours"], f["properties"]["season"])
            for n, f in markets.items()} == expected

    f = markets["Marché à Cahors"]
    assert f["geometry"]["coordinates"] == [1.4397665, 44.4447508]
    p = f["properties"]
    assert p["overlay"] == "gastro"
    assert p["source_url"] == "https://www.tourisme-lot.com/offres/marche-a-cahors-cahors-fr-3457366/"
    assert p["description"].startswith("Pendant la durée des travaux sur la Place Chapou")
    assert p["dietary_fit"] == "vegan"
    assert "Rocamadour" in p["speciality"]
    assert markets["Marché de Moissac"]["geometry"]["coordinates"] == [1.085925, 44.10382]
    # No products named in the listing -> no dietary fit.
    assert markets["Marché à Maxou"]["properties"]["dietary_fit"] is None

    # Producers carry no market properties.
    assert all("days" not in f["properties"] for f in geo["features"] if f["properties"]["category"] != "Market")

    # KML pin lists the market days.
    root = ET.fromstring(overlay.kml(geo, folder="category"))
    pins = {pm.findtext(f"{KML}name"): pm for pm in root.iter(f"{KML}Placemark")}
    desc = pins["Marché de Moissac"].findtext(f"{KML}description")
    assert "Days: Saturday, Sunday<br>Hours: 07:00–13:00<br>Season: all year" in desc


def test_classification_is_reused():
    # Rerun with no source changes: every classified place matches its hash, nothing to reclassify.
    pages = gastro_pages()
    classes = gastro_classifications()
    first = gastro.build(get=pages.__getitem__, classifications=classes, as_of="2026-12-18")
    log = io.StringIO()
    with contextlib.redirect_stderr(log):
        again = gastro.build(get=pages.__getitem__, classifications=classes, as_of="2026-12-18")
    assert again == first
    assert log.getvalue().count("unclassified:") == 4


if __name__ == "__main__":
    test_swimming_overlay()
    test_gastro_overlay()
    test_markets()
    test_classification_is_reused()
    print("ok")
