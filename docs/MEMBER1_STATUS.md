# Member 1 - status against the brief

| Responsibility | Status | Where |
|---|---|---|
| Integrate satellite/GIS datasets | **Done with real data**: Landsat LST/NDVI/NDBI, WorldCover, Copernicus DEM for 250 wards (2022 delimitation) + 1,417 grid cells, plus WorldPop population; OSM hospitals (all Delhi) and schools (west half). Pending: remaining OSM layers (`MISSING_FILES.md`). | `scripts/fetch_*.py`, `data/raw/` |
| Heat, vegetation, built-up analysis | Done | `civitas/analysis.py`, `civitas/zonal.py` |
| Land suitability scoring (+ exclusions) | Done | `analysis.py`, `config.SUIT_WEIGHTS` |
| Colour-coded risk zones | Done (Red/Orange/Yellow/Green + Blue opportunity) | `/api/zones` |
| Recommendations | Done (rule-based, quote each zone's own numbers) | `civitas/recommendations.py` |
| FastAPI endpoints | Done, 16 tests pass | `civitas/api.py`, `docs/API_CONTRACT.md` |
| **Deliverable: working engine returning risk maps, scores, recommendations** | **Working on real data now** (`data_quality: real`); demo set only appears if `data/processed/` is removed | |

## What changed in this final version (vs civitas-m1 + update2 + loose files)
* Merged: base `civitas-m1.zip` + `civitas-update2.zip`. The loose `config (1).py` / `civitas_config_FIXED.py`, `fetch_satellite.py`,
  `verify_data.py` were OLDER snapshots of files already in update2 (they lack the population weight, `POP_EXCLUDE_QUANTILE`, raster cache,
  population check) - superseded, not used. `scenario.py` and `fetch_osm.py` were identical to update2.
* Ward map switched to the 250-ward 2022 delimitation (`delhi_wards.json`), converted, sorted by ward number (W001 = ward 1).
* **Bug fixed - scenario greening was counted at half value** in reported green %, green level and risk (the temperature drop used the full
  value). New green is now split between tree and grass so it is counted fully. Regression test added.
* Stale-data guard: statistics for a different ward list are refused (503) instead of landing on the wrong wards.
* Demo fallback (clearly labelled, see README) so Members 2/3 are not blocked; real data always takes priority.
* `scripts/fetch_all.py` one-command real-data run; `crop_pct` added to required columns; `rasterio` moved to `requirements.txt`
  (the tests import it); removed a bool-negation deprecation in `_eligible`; DB export flags demo rows `is_synthetic=1`.

## Update: combined package
* Member 1's latest `civitas/*.py` were merged: `zones.py` (ward fingerprint = hash of `zone|name|ward_no` lines, which is what the shipped `meta.json` was stamped with) and `config.py` (`crop_pct` is a required core column, because the scenario temperature model uses it). The package's own `engine.py`, `api.py` and `access.py` were kept: they additionally refuse partial OSM types (schools, west half only) in `access_score` and expose `osm_coverage`. `analysis.py` / `scenario.py` differ only in cosmetic or safer details (green share capped before the tree/grass split). The `__pycache__` `.pyc` files were not included (Python 3.13 bytecode, regenerated automatically).
* Landsat/DEM/WorldCover rasters were downloaded on Member 1's machine (STAC query verified live: 290/290 wards, 1,507 cells, mean ward LST 43.2 C); this package recomputes the zonal statistics **offline from those cached rasters**. `verify_data.py`: ALL CHECKS PASSED.
* OSM: `scripts/import_osm_cache.py` turns the Overpass answers that were received into `facilities.csv`; a type only feeds `access_score` if all quadrants of Delhi are covered (`osm_coverage.json`) - hospitals yes, schools no (east half missing).
* `fetch_satellite.py` now needs no internet at all when `.cache/` holds the rasters.
* WorldPop URL in `fetch_population.py` is still **untested live**.

## Still pending (cannot be done without internet / a decision)
1. The items in `MISSING_FILES.md` (remaining OSM layers, ventilation).
2. After real data lands, eyeball `/api/summary`: `uhi_c` is measured against the least-built-up zones, which in a dry season can be
   hot cropland (so UHI may look small or negative) - tune or explain; and check the scenario `warnings` / R².
3. Decide whether to merge NDMC + Cantonment into the ward map (blank on the map today, ~98 km2) - see README.
4. Known, documented limits: `ventilation_score` empty (no data source), `access_score` needs OSM, DEM drainage is a proxy, weights are assumptions.
