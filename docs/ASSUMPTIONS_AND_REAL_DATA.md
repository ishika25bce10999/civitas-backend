# Assumptions, proxies and how to replace them with real data

**Demo data:** `data/demo/` (used only when `data/processed/` is absent) is **synthetic** - a made-up smooth Delhi-shaped pattern on the real
ward boundaries, for UI integration only. Every API output is labelled `demo_synthetic` while it is in use. It is not a result of any kind.

Honest rule: nothing in `data/processed/` is invented - it is measured by satellite or mapped by OSM.
But some **modelling choices** are mine, and some inputs are **proxies**. Each one is listed here with its fix.
Items marked **(verify)** are things I believe but could not check from my sandbox - confirm before you cite them.

## A. Proxy data (a stand-in for the thing you really want)

| # | Where used | What it really is | Real data to get instead |
|---|---|---|---|
| 1 | `lst_c` -> heat level, heat_score | Landsat **daytime surface** temperature (Apr-15 Jun, 2024-26), not air temperature | Station air temperature: IMD (Safdarjung, Palam etc.) via IMD data portal / Delhi CPCB-DPCC stations. Night-time LST: ECOSTRESS or MODIS (night). Keep Landsat for the spatial pattern; use stations to validate it. |
| 2 | `elev_m` -> drainage level, flood exclusion | **Copernicus DEM is a surface model** (includes buildings/trees) and "low = flood-prone" is a relative proxy | Bare-earth DEM (FABDEM - check its non-commercial licence); Delhi Irrigation & Flood Control Dept drain network and flood/waterlogging-prone points; CWC/NDMA Yamuna flood-hazard maps; Delhi Traffic Police/MCD/PWD waterlogging-point lists. |
| 3 | `protected` / site exclusions | If `fetch_osm.py` was run: OSM forest/nature-reserve/protected-area polygons (real but only as complete as OSM). If not run: **proxy** = tree cover >=40% or water >=20% (flag `protected_source`) | Delhi Ridge notified boundaries and Yamuna floodplain/"Zone O" from the **DDA Master Plan Delhi 2041 GIS layers**; Protected Planet/WDPA protected areas (e.g. Asola Bhatti sanctuary **(verify)**); Delhi Forest Dept. |
| 4 | `built_pct`, tree/green % | ESA WorldCover **2021** (10 m) | Newer: Dynamic World (Sentinel-2) for 2025/26; building footprints from Google Open Buildings / Microsoft Building Footprints for true built-up. |
| 5 | `access_score` | Relative nearness to **OSM** facilities. **Today: hospitals only** (652 mapped hospitals, all of Delhi); schools cover only the west half so they are excluded until the east tiles arrive; parks/transit not fetched yet. OSM is volunteer-mapped, so completeness varies | Official lists: Delhi Health Dept hospitals, Directorate of Education schools, DMRC/DTC stop data (GTFS - DMRC & Delhi open transit data portal **(verify)**). Also use *network* travel time instead of straight-line distance. |
| 6 | `ventilation_score` | **Left empty on purpose** - no real source is wired in | Derive from building footprints+heights (frontal-area index) or a wind-corridor study; Google Open Buildings 2.5D Temporal gives heights for India **(verify coverage)**. |
| 7 | Zones = wards | **Today the 250 MCD wards (2022 delimitation) are loaded** (`data/raw/README.md`) (GSDL Delhi via OpenCity, `data/raw/delhi_wards_2022_esri.json`). It covers MCD only (~1,395 km2): **NDMC and Delhi Cantonment (~98 km2) are missing**, so they are blank on the map and not in city totals. | Merge in NDMC + Cantonment boundaries (the 2012 DataMeet file `data/raw/delhi_wards_2012.geojson` has them as `NDMC_n` / `CANT_n` polygons - verified to account for the missing area) and re-run `fetch_satellite.py`; or state the coverage when presenting. |
| 8 | Population (now included via `fetch_population.py`) | WorldPop **2020 modelled estimate** at 100 m (not a census count); feeds the exposure term of risk and excludes populated zones from new-city 'opportunity' | Census 2011 ward/HLB population (Delhi Statistical Handbook) or Census 2027 when released; compare totals as a sanity check. |
| 9 | 3D heights (Member 2) | API gives no building heights | OSM `height`/`building:levels` (sparse) or Google Open Buildings Temporal heights. |

## B. Adjustable assumptions (my choices, all in `civitas/config.py`)

| Setting | Value | Why it is an assumption | How to ground it |
|---|---|---|---|
| `RISK_WEIGHTS` | heat .30, green .25, density .15, drainage .10, exposure (population) .20 | Subjective, like every composite index | (a) Use an IPCC-style Hazard x Exposure x Vulnerability structure with population (item 8); (b) data-driven weights (entropy / PCA) - ask me and I'll add; (c) cite a published Delhi heat-vulnerability paper and copy its weights; (d) calibrate to heat-illness hospital admissions if you can obtain them. |
| `HEAT_QUANTILES`, `DRAIN_QUANTILES`, `RISK_QUANTILES` | P50/P75/P90 etc. | Levels are **relative to Delhi** - 10% of zones will always be "critical" | Replace with absolute thresholds from a standard (e.g. IMD heat-wave criteria for air temp; a LST threshold from literature). |
| `GREEN_LOW_PCT` 20/10/5, `GREEN_TARGET_PCT` 20, `GREEN_FULL_SCORE_PCT` 30 | my picks | Not statutory | Use **URDPFI Guidelines 2015** open-space norms and **MPD-2041** green/open-space provisions; WHO's commonly cited 9 m^2/person (needs population, item 8). |
| `DENSITY_HIGH_PCT` 50/70/85 | my picks | Built-up % has no official "too dense" line | Use MPD-2041 ground-coverage/FAR norms per land-use zone. |
| `TREE_EXCLUDE_PCT` 40, `WATER_EXCLUDE_PCT` 20, `ALREADY_BUILT_PCT` 60 | my picks | Proxy cut-offs for the new-city exclusions | Replace with real protected/land-use layers (item 3) and the Master Plan land-use map. |
| `POP_EXCLUDE_QUANTILE` | 0.60 | zones above the 60th percentile of population density are not 'vacant' | Replace with a land-use / census-based definition. |
| `SUIT_WEIGHTS`, `SLOPE_FULL_PENALTY_DEG`, `OPPORTUNITY_QUANTILE` 0.70 | my picks | Policy choices | Ask a planner for criteria weights (AHP survey of 3-5 people is accepted practice); cite it. |
| `PROTECTED_MIN_FRAC` 0.5 | my pick | Overlap share to call a zone protected | Use parcel-level overlay instead of zone-level. |
| `PRESET_GREEN_PP` 10/5, `PRESET_DENSITY_REDUCTION_PCT` 10 | my picks | Size of the "recommended package" | Set from MPD-2041 targets or the client's budget. |
| Half of new green counts as tree canopy (`scenario.apply_changes`) | 0.5 | Assumption | Use local species/canopy plans. |
| `HOT_SEASON` Apr 1-Jun 15, `DEFAULT_YEARS`, `MAX_CLOUD` 30, `MIN_VALID_OBS` 3 | my picks | Sampling choices | Defensible defaults; change with `--years/--cloud`. State them in the pitch. |
| `GRID_CELL_M` 1000, `GRID_MIN_COVER` 0.4 | my picks | Resolution trade-off | 500 m is possible (slower). |

## C. The scenario model
Temperature change = OLS fit of LST on built-up%, green% and cropland% across Delhi's own zones, applied to the *change* only
(cropland is its own term because harvested/fallow fields are the hottest land in the dry season). New green is split 50/50 into tree and grass cover.
It is correlation, not causation (green areas are also where water/soil differ). The API returns R^2, coefficients and
standard errors - show them. Real alternatives: published greening-cooling coefficients for Indian cities (cite them),
or a microclimate model (ENVI-met / UMEP) for a pilot ward.

## D. What to say to judges
"Zones, temperature, land cover and elevation are measured by satellite; facilities and protected land come from
OpenStreetMap; weights and thresholds are transparent, adjustable planning assumptions; scenario cooling is a
statistical estimate. It is decision support, not an approved plan."
