# Holiday research

Research holiday destinations and what there is to do nearby, as Google Maps overlays
(swimming spots, gastronomy, natural highlights, other activities).

## Layout

- `scrapers/` — one script per source. Python stdlib only, each writes KML to stdout.
- `overlays/` — generated KML files, one per category + region.

## Using an overlay in Google Maps

1. Open [Google My Maps](https://www.google.com/mymaps) and create a new map.
2. **Import** a layer and pick a `.kml` file from `overlays/`.
3. Each department is a folder; click a pin for description, type and source link.
   The map shows up in the Google Maps app under *Saved > Maps*.

## Overlays

| File | Source | Contents |
|------|--------|----------|
| `overlays/swimming-lot-tarn-et-garonne.kml` | [spot-de-baignade.fr](https://www.spot-de-baignade.fr/) | 46 swimming spots (Lot 37, Tarn-et-Garonne 9) |

Regenerate:

```
python scrapers/spot_de_baignade.py lot tarn-et-garonne > overlays/swimming-lot-tarn-et-garonne.kml
```

Any department slug from the site works (e.g. `dordogne`, `aveyron`). Spots whose page has
no valid coordinates are skipped with a warning; fix known source typos in `OVERRIDES`.
