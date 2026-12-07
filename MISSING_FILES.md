# Still to upload / still pending

The backend serves REAL data (see README): 250 MCD wards (2022), 1,417 grid cells, WorldPop population, OSM hospitals. These inputs are not in the package yet; nothing is faked in their place.

No longer missing: the 250-ward map and population (`population_wards.csv` / `population_grid.csv`, total ~19.2 M for the 250 MCD wards).

| Missing | Effect today | How it gets added |
|---|---|---|
| OSM schools in the **east half** (south-east + north-east tiles) | schools are listed by `/api/facilities` but flagged partial and NOT used in `access_score` | re-run `python scripts/fetch_osm.py` (or send the missing Overpass `.json` tiles from `cache/`), then `python scripts/import_osm_cache.py cache` |
| OSM parks, transit hubs, fire & police stations, protected land | not present: `access_score` is hospitals only; `/api/facilities?facility_type=public_transport_hub` is empty (3D map shows no stations); `protected` uses the land-cover proxy | same as above |
| `ventilation_score` | stays null (no real source wired in) | needs building-footprint/height data - see docs/ASSUMPTIONS_AND_REAL_DATA.md |
