# Holiday research

Research holiday destinations and what there is to do nearby, as Google Maps overlays
(swimming spots, gastronomy, natural highlights, other activities).

## Layout

- `scrapers/` — one script per overlay, one function per source within it. Python stdlib only, each writes a
  GeoJSON overlay to stdout. `scrapers/overlay.py` holds the shared overlay format and page fetching, and turns a
  GeoJSON overlay into KML.
- `overlays/` — generated overlays, one per category + region: `.geojson` (the data, with a
  `data_as_of` date) and `.kml` (generated from it, for Google My Maps).
- `tests/` — the overlay-build test, run on saved source pages in `tests/fixtures/`.

## Web map

Live map: <https://danuthung.github.io/holiday-research/> (no login; on a phone, use
*Add to Home Screen*). GitHub Pages serves the repo root of `main`, so every push to `main`
updates the live map within a few minutes.

`index.html` is a static Leaflet + OpenStreetMap page that shows every overlay listed in its `OVERLAY_FILES`.
It fetches the GeoJSON, so serve the repo root instead of opening the file directly:

```
python -m http.server
```

Then open <http://localhost:8000/>. Add a new overlay's `.geojson` to `OVERLAY_FILES` in `index.html`.

## Using an overlay in Google Maps

1. Open [Google My Maps](https://www.google.com/mymaps) and create a new map.
2. **Import** a layer and pick a `.kml` file from `overlays/`.
3. Each department is a folder; click a pin for description, type and source link.
   The map shows up in the Google Maps app under *Saved > Maps*.

## Overlays

| File | Source | Contents |
|------|--------|----------|
| `overlays/swimming-lot-tarn-et-garonne.geojson` / `.kml` | [spot-de-baignade.fr](https://www.spot-de-baignade.fr/) | 46 swimming spots (Lot 37, Tarn-et-Garonne 9) |
| `overlays/gastro-lot-tarn-et-garonne.geojson` / `.kml` | [Tourisme Occitanie, les producteurs](https://www.tourisme-occitanie.com/loisirs/local-et-gourmand/agritourisme-en-occitanie/les-producteurs/); [Tarn-et-Garonne Tourisme, nos producteurs](https://www.tourisme-tarnetgaronne.fr/deguster/nos-producteurs/) and [nos marchés](https://www.tourisme-tarnetgaronne.fr/deguster/nos-marches/); [Lot Tourisme, marchés](https://www.tourisme-lot.com/agenda/marches/) | 498 producers (Lot 166, Tarn-et-Garonne 332; 217 Occitanie fiches merged into Tarn-et-Garonne listing entries), 92 markets (Lot 62, Tarn-et-Garonne 30), one KML layer per category |

Regenerate:

```
python scrapers/spot_de_baignade.py lot tarn-et-garonne > overlays/swimming-lot-tarn-et-garonne.geojson
python scrapers/overlay.py overlays/swimming-lot-tarn-et-garonne.geojson department > overlays/swimming-lot-tarn-et-garonne.kml
```

The second argument of `overlay.py` is the feature property that becomes the KML folder (My Maps layer).

Any department slug from the site works (e.g. `dordogne`, `aveyron`). Spots whose page has
no valid coordinates are skipped with a warning; fix known source typos in `OVERRIDES`.

### Gastro overlay

```
python scrapers/gastro.py > overlays/gastro-lot-tarn-et-garonne.geojson
python scrapers/overlay.py overlays/gastro-lot-tarn-et-garonne.geojson category > overlays/gastro-lot-tarn-et-garonne.kml
```

Sources: the Occitanie listing's "dégustation" fiches for each department in `DEPARTMENTS` (46, 82) and the
Tarn-et-Garonne listing. A place in both (same name after normalising, within 300 m) is merged into one, keeping
the Tarn-et-Garonne record; the build logs each as `merged:`. Fetching waits 0.5 s between pages and sends an
identifying user agent.

Each place's category, products and speciality come from `data/gastro-classifications.json`, keyed by source URL.
Claude fills it in a Claude Code session from the description and the listing's product types; there is no API
script. An entry only counts while its `hash` matches the page, so the build lists new or changed places on
stderr as `unclassified:` (they stay in the GeoJSON and web map as "unclassified"; the KML, limited to 10 My Maps
layers, leaves them out and lists them on stderr). Ask Claude to classify those, then rerun.
Category `unclassified` marks a place Claude looked at whose description names no products; it stays reported.
Category `excluded` drops a non-food place. Markets get category `Market`; their days, hours and season come from the
listing's opening times (null, shown as unknown, when it gives none). The Lot lists dated weeks ahead, so a
market listed for a year or more (weekly or every other week) counts as "all year", and a first or last date
that is only the edge of that listing window is shown as unknown. Products must come from `PRODUCTS` in `scrapers/gastro.py`;
dietary fit is derived from them.

## Tests

```
python tests/test_overlay_build.py
```

Stdlib only, no network: the build runs on saved source pages (`tests/fixtures/`, a JSON map of URL to
response body) and the test checks the GeoJSON and KML it produces.
