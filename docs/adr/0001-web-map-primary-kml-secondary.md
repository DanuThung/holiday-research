# A web map is the main output, KML is secondary

The repo started out as "Google Maps overlays", but the main deliverable is now a self-made web map (Leaflet + OpenStreetMap)
that works on desktop and mobile. KML for Google My Maps is still exported as a by-product. Gastro places need filtering by
category, dietary fit and market weekday. My Maps can't do that: it allows only 10 layers, puts each marker in exactly one
layer, and its only filter is switching whole layers on or off. The cost is that Google Street View and reviews are not in the
map itself; each marker links out to Google Maps instead.
