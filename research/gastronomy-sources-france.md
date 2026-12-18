# Gastronomy sources for France (Lot / Tarn-et-Garonne)

Researched 2026-12-18. The goal is a French equivalent of the Slow Food Foundation site: traditional
specialities, and where to find them on a map.

## Recommended

### 1. Tarn-et-Garonne Tourisme: "Nos producteurs"
https://www.tourisme-tarnetgaronne.fr/deguster/nos-producteurs/

- 289 producers, with filters by speciality and commune, and a map view.
- Each detail page (`/producteur/<slug>/`) contains `"latitude"` and `"longitude"` in its HTML,
  so it can be scraped the same way as spot-de-baignade.
- Covers farms, wineries, breweries, canneries and shops.

### 2. Tourisme Occitanie: "Les producteurs" (regional, covers Lot too)
https://www.tourisme-occitanie.com/loisirs/local-et-gourmand/agritourisme-en-occitanie/les-producteurs/

- 2,666 producers across Occitanie. Detail pages are under `/fr/fiche/degustation/...`; Lot producers have
  IDs that contain `046` and Tarn-et-Garonne ones contain `TFOSITRA2_DEG`.
- Detail pages have the address, contact details and coordinates (in the "Calculez votre itinéraire" link,
  `google.com/maps/dir//<lat>,<lng>/`). Example: Ferme de la Borie du Moulin, Lalbenque.
- This is the best single source for the Lot. The Lot's own listing
  (https://www.tourisme-lot.com/deguster/liste-producteurs/) loads its entries with JavaScript and shows
  no coordinates in the HTML.

### 3. DATAtourisme (national open data, the same feed behind 1 and 2)
https://www.data.gouv.fr/datasets/datatourisme-la-base-nationale-des-donnees-publiques-dinformation-touristique-en-open-data

- Tourist offices publish their listings here under the Licence Ouverte. Every entry is geolocated and has
  a category and an INSEE commune code.
- It needs a (free) account and a custom feed filtered on departments 46/82. That's more setup than scraping,
  but it's the same structure for every French department, which matters once more destinations are added.

## Context layers (what the specialities are, not where to buy them)

- **AOP/IGP products (INAO)**: Rocamadour cheese (AOP), Chasselas de Moissac (AOP), Agneau fermier
  du Quercy (IGP), Melon du Quercy (IGP), Noix du Périgord (AOP), Cahors and Coteaux du Quercy wines.
  Each has a defined production area rather than a single point.
- **Sites Remarquables du Goût**: Moissac (Chasselas, since 2003). The Lalbenque truffle market is listed
  as an SRG by some local sources; not confirmed.
- **French intangible heritage inventory (Ministère de la Culture)**: entries for the black truffle at
  Lalbenque and the culture of the Chasselas de Moissac.
- **Lot Tourisme "produits du terroir"**: https://tourisme-lot.com/produits-du-terroir describes truffle,
  saffron, Rocamadour, Cahors wine, walnuts, duck, Quercy lamb, lavender and more.

## Not useful here

- **Slow Food Foundation (Ark of Taste / Presidia) for France**: the listing gives a region only, with no
  location. No Lot or Tarn-et-Garonne products were found in the part of the list that could be read,
  and no French Presidia were visible.
- **Bienvenue à la ferme**: about 80 farms in the Lot, but most of them also appear in the tourist-office
  listings above.
