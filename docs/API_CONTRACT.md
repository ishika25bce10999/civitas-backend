# CIVITAS API contract (Member 1 -> Members 2 & 3)

Base URL `http://localhost:8000` - CORS open. Interactive docs: `/docs`. All geometry is GeoJSON, EPSG:4326 (lon, lat).
If data is not ready every data endpoint returns `503 {"detail": "...run scripts/fetch_satellite.py"}`.

> **DEMO vs REAL data.** Until `python scripts/fetch_all.py` has been run, the API serves a *synthetic demo set* so you can build against it.
> Check `data_quality` (`"real"` | `"demo_synthetic"`) in `/api/health`, `/api/meta`, `/api/summary`, `/api/scenario`, and in `metadata` of every
> GeoJSON; `is_synthetic` is on every feature, and every response carries header `X-Civitas-Data-Quality`. When it is `demo_synthetic`,
> **show a visible "DEMO DATA" badge in the UI** (use `warning` for the text). The schema is identical for real data - nothing else changes.

Levels: `critical` (red #D32F2F) · `high` (orange #F57C00) · `moderate` (yellow #FBC02D) · `suitable` (green #388E3C) · `opportunity` (blue #1976D2)

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | `{status: "ok" | "data_not_ready", layers: ["wards","grid"], data_quality, warning}` |
| `GET /api/meta` | legend, weights, data sources, assumptions |
| `GET /api/zones?layer=wards|grid&mode=regeneration|new_city` | GeoJSON FeatureCollection (main map layer) |
| `GET /api/zones/{layer}/{zone_id}` | one zone: all metrics + `recommendations[]` + geometry (for click panels) |
| `GET /api/recommendations?layer=&level=&parameter=&limit=` | ranked recommendation cards |
| `GET /api/summary?layer=` | city totals, counts/area per level, top risk & top opportunity zones, thresholds |
| `POST /api/scenario` | what-if; returns before/after summaries + per-zone after-state |
| `GET /api/facilities?facility_type=` | real OSM facility points -> `{items:[...], facilities:[...] (same list), coverage}`; `coverage.complete_types` / `partial_types` tell which types cover all of Delhi (today: hospitals complete, schools west half only; no transit/parks yet, so `public_transport_hub` is empty) |
| `GET /api/report?layer=` | Markdown report (plain text) |

## Feature properties (`/api/zones`)
`zone_id, name, area_km2, lst_c, uhi_c, ndvi, built_pct, green_pct, tree_pct, water_pct, crop_pct, elev_m, slope_deg,
risk_score (0-100), suitability (0-100), heat_level, green_level, density_level, drainage_level, risk_level,
site_level, site_reason, level, colour`, plus the team-contract fields: `grid_id, heat_score, vegetation_score, builtup_score, ventilation_score (null), access_score (null until fetch_osm.py), protected, protected_source, climate_vulnerability (0-100 int), risk_band (Low|Moderate|High|Critical), risk_colour_name (green|yellow|orange|red), suitability_score (0-1)`.
Also: `pop, pop_density` (WorldPop 2020 estimate; null only if `population_*.csv` is absent), `is_synthetic` (bool). `access_score` is currently based on hospitals only (other facility types are not complete yet - see `/api/facilities` `coverage`).
Zones: `layer=wards` = the ward map in `data/raw/delhi_wards.geojson` (`zone_id` `W001`..; **currently the 250-ward 2022 map - read the count from the data, do not hard-code it**; W001 = ward no. 1 and NDMC/Cantonment are not covered), `layer=grid` = ~1 km cells (`G<ix>_<iy>`).
`level`/`colour` = overall risk when `mode=regeneration`, site class when `mode=new_city` - **just paint with `colour`**.
To colour by a single parameter use e.g. `heat_level` with the legend colours.

## For Member 2 (3D / comparison)
* Extrude zones by `built_pct` (e.g. height = f(built_pct)); the API gives no building heights - that is a visual choice, label it so.
* Old vs New: fetch `/api/zones` (old) and `POST /api/scenario` -> `zones_after[zone_id]` has the same fields + `level`/`colour`;
  join on `zone_id` to the *same* geometry so both views share scale/camera.

## For Member 3 (dashboard)
`POST /api/scenario` body (all optional, at least one required):
```json
{ "layer": "wards",
  "preset": "recommended",
  "global_green_increase_pp": 0, "global_density_reduction_pct": 0,
  "target_heat_levels": ["critical","high"],
  "changes": { "<zone_id>": { "green_increase_pp": 8, "density_reduction_pct": 10 } } }
```
Response keys: `n_changed_zones, changed_zones[] (lst/green/built/risk before-after), summary_before, summary_after,
zones_after{zone_id: {...props, level, colour}}, temperature_model{r2,b_built,b_green,...}, warnings[], disclaimer`.
Show `warnings` and `disclaimer` in the UI. Modes: Urban Regeneration = `mode=regeneration`; New City = `mode=new_city`.
