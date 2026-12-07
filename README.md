# CIVITAS - Member 1: Urban Intelligence Engine + API (Delhi)

Analysis engine and FastAPI backend for CIVITAS (successor of CityLungs). It turns satellite data into colour-coded
risk zones, new-city suitability scores, recommendations and what-if scenarios for Delhi. Members 2 (3D/maps) and
3 (frontend) consume it over REST/GeoJSON - see `docs/API_CONTRACT.md`.

## Quick start (Windows)
1. Unzip, open `cmd` inside the folder
2. `python -m venv .venv`
3. `.venv\Scripts\activate`
4. `pip install -r requirements.txt`
5. `uvicorn civitas.api:app --port 8000`
6. Map data: <http://localhost:8000/api/zones?layer=grid> - interactive docs: <http://localhost:8000/docs>

(macOS/Linux: `source .venv/bin/activate`.)  Tests: `python -m pytest -q` (15 pass, 1 skipped until the 250-ward Esri file is present).

### Data status of THIS package (real, not demo)
`data/processed/` already holds **real** results: Landsat 8/9 surface temperature / NDVI / NDBI, ESA WorldCover 2021 land cover and Copernicus DEM
elevation for **250 wards (2022 MCD delimitation) + 1,417 one-km cells**, computed from rasters downloaded from Microsoft Planetary Computer, plus **652 real OSM hospitals**
and 236 OSM schools (west half of Delhi only - flagged partial, not scored). So the steps below give *real* numbers straight away and
`/api/health` shows `"data_quality": "real"`. WorldPop population (2020 estimate) is included and feeds the exposure term of risk. Only the remaining OSM layers are still pending: see `MISSING_FILES.md`.
The text below describes the demo fallback, which only applies if `data/processed/` is ever deleted.

### IMPORTANT - what you would see without data/processed is DEMO data until you run the real fetch
The zip ships with **ward boundaries (real)** but **no downloaded satellite statistics** - those need internet access to
Microsoft Planetary Computer / WorldPop / OpenStreetMap and could not be downloaded when this package was built.
So that Members 2 and 3 can build against a working API today, the server falls back to a **synthetic demo set**
(`data/demo/`, made by `scripts/make_demo_data.py`). It is loudly labelled:

* server console shows a `DEMO DATA` banner at start-up
* `/api/health` and `/api/meta`: `"data_quality": "demo_synthetic"` + `warning`
* every GeoJSON: `metadata.data_quality`, `metadata.warning`, and `is_synthetic: true` on every feature
* every response has header `X-Civitas-Data-Quality: demo_synthetic`; the Markdown report starts with the warning
* `scripts/build_database.py` writes `is_synthetic=1` rows

**Never show demo numbers to judges as results.** To switch to real data (once, on a machine with internet, 15-30 min):
```bash
pip install -r requirements-fetch.txt
python scripts/fetch_all.py            # check -> satellite -> verify -> population -> OSM -> database
#   python scripts/fetch_all.py --skip-osm     if OpenStreetMap/Overpass is blocked on your network
```
then restart `uvicorn`. Real files in `data/processed/` always win; the banner disappears and `data_quality` becomes `"real"`.
**Commit/share `data/processed/` with the team** so nobody else has to re-run it.

## Data
| Layer | Source | Used for | Shipped? |
|---|---|---|---|
| 250 MCD ward polygons (2022 delimitation) | GSDL Delhi via OpenCity (`data/raw/delhi_wards_2022_esri.json` -> `delhi_wards.geojson`) | zones | yes (real) |
| Landsat 8/9 Collection 2 Level-2 | USGS via Microsoft Planetary Computer | land-surface temperature, NDVI, NDBI | no - `fetch_satellite.py` |
| ESA WorldCover 2021 (10 m) | via Planetary Computer | built-up / tree / shrub / grass / crop / bare / water % | no - `fetch_satellite.py` |
| Copernicus DEM GLO-30 | via Planetary Computer | elevation, slope (drainage proxy) | no - `fetch_satellite.py` |
| WorldPop 2020 (100 m) | data.worldpop.org | population / exposure term of risk | no - `fetch_population.py` |
| OpenStreetMap | Overpass | hospitals/schools/parks/transit, protected land | partly: hospitals (all Delhi) + schools (west half) in `data/raw/osm_cache/`, imported with `import_osm_cache.py`; rest via `fetch_osm.py` |

No account or API key is needed for any of them. If neither real nor demo data exists the API answers `503` with the command to run.
`scripts/verify_data.py` runs physical sanity checks on fetched data (all must PASS before you present it).

**Ward map in use: the 250-ward 2022 MCD delimitation** (`data/raw/delhi_wards.geojson`, converted from `delhi_wards_2022_esri.json`). The old 290-polygon DataMeet map is kept as `data/raw/delhi_wards_2012.geojson`.

**Ward-map coverage (250-ward file):** the 250-ward file is the MCD delimitation (~1,395 km2). It does **not** include NDMC (Lutyens' Delhi) or
Delhi Cantonment (~98 km2 vs the old 290-ward file / ~1,483 km2 NCT), so those areas are blank on the map and absent from city totals.
Say so if asked. The previous 290-ward DataMeet file is kept as `data/raw/delhi_wards_2012.geojson`; it contains exactly these areas as
`NDMC_n` and `CANT_n` polygons if you decide to merge them into the ward map later (then re-run `fetch_satellite.py`).

**Stale-data guard:** zone ids are positional (`W001` = ward no. 1 ... `W250`). Statistics fetched for a different ward map are
refused (`503` "computed for a different ward map") instead of being attached to the wrong wards. If you change the ward file,
re-run `fetch_satellite.py` (rasters are cached in `.cache/`, so it takes seconds) - and `make_demo_data.py` for the demo set.
Other ward files: `python scripts/import_wards.py <file.kml|geojson|shp|esri.json>`.

## How it works
* **Zones**: 250 real wards (`layer=wards`) and ~1 km grid cells clipped to the ward area (`layer=grid`, finer, best for 3D).
* **Four risk parameters**, each Red/Orange/Yellow/Green: heat (LST vs Delhi distribution), green cover (tree+shrub+grass %),
  built-up density, drainage (low elevation, DEM proxy); plus population exposure when WorldPop is loaded. Overall risk =
  weighted score (`config.RISK_WEIGHTS`).
* **New-city mode**: suitability 0-100 with hard exclusions (protected/forest-like land, water, already built-up, densely
  populated, low-lying). Top 30% of eligible zones = Blue "opportunity".
* **Scenarios**: `POST /api/scenario` - add green / reduce density. Temperature response is an OLS fit of LST on built-up%,
  green% and cropland% across Delhi's own zones (reported with R², coefficients, warnings). Before/after use the same fixed thresholds.
* **Recommendations** are rule-based; each quotes that zone's measured numbers.

## Be upfront with judges about limits
* Heat = pre-monsoon (1 Apr-15 Jun) **daytime** Landsat surface temperature, not air temperature.
* DEM is a surface model (includes buildings/trees); drainage is a relative proxy, not a flood model.
* Ridge/Yamuna-floodplain/Master-Plan land use are **not** in the data unless OSM has them; exclusions are proxies. Decision support only.
* Scenario cooling is statistical (correlation across zones), not a physics simulation.
* All thresholds/weights are adjustable assumptions in `civitas/config.py`, not statutory standards.
* Read `docs/ASSUMPTIONS_AND_REAL_DATA.md` - what is proxy/assumption and how to replace it.

## Layout
```
civitas/    config.py analysis.py scenario.py recommendations.py engine.py api.py zones.py zonal.py access.py
scripts/    fetch_all.py fetch_satellite.py fetch_population.py fetch_osm.py verify_data.py build_database.py
            import_wards.py make_demo_data.py
data/raw/   delhi_wards.geojson (real, 250 wards)  delhi_wards_2022_esri.json (source)  delhi_wards_2012.geojson (old, 290)
data/demo/  SYNTHETIC fallback (labelled)           data/processed/ (created by the fetch scripts - real data)
docs/       API_CONTRACT.md (Members 2 & 3)   ASSUMPTIONS_AND_REAL_DATA.md
database/   team SQL schemas (SQLite + PostGIS)    tests/
```
Tests use synthetic numbers in temp dirs only; they never touch `data/processed`.
