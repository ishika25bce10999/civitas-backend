#!/usr/bin/env python
"""Generate a SYNTHETIC DEMO dataset in data/demo/ so the API, 3D map and dashboard can be built and tested offline.

   *** These numbers are NOT satellite measurements. They are a smooth, made-up Delhi-shaped pattern ***
   (dense core -> cropland edge, a green "ridge" band, low ground near the Yamuna) on top of the REAL ward boundaries.

The API uses data/demo/ only when data/processed/ has no real data, and then labels EVERYTHING as demo:
  /api/health + /api/meta (data_quality="demo_synthetic", warning), every GeoJSON (metadata + `is_synthetic` per feature),
  the X-Civitas-Data-Quality response header, the Markdown report, and a banner in the server console.
Real data (python scripts/fetch_all.py) always takes priority and the demo set is then ignored.

  python scripts/make_demo_data.py            # (re)generate - needed again if data/raw/delhi_wards.geojson changes
"""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from shapely.geometry import box

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from civitas import config as C                                         # noqa: E402
from civitas.zones import build_grid, grid_zone_id, load_wards, wards_fingerprint   # noqa: E402

CORE = (77.21, 28.64)                                                   # Connaught Place area
RIDGE = [(77.19, 28.69, 0.025), (77.17, 28.59, 0.025), (77.18, 28.52, 0.03), (77.21, 28.47, 0.045)]   # lon, lat, sigma(deg)
TOTAL_POP = 20.5e6                                                      # demo total, Delhi order of magnitude


def field(lon, lat, rng):
    """All indices as smooth functions of position + small noise. Returns a DataFrame (no zone_id)."""
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    n = len(lon)
    dist_km = np.hypot((lon - CORE[0]) * 98.0, (lat - CORE[1]) * 111.0)
    urban = 1 / (1 + np.exp((dist_km - 13) / 5))                         # 1 in the core, ~0 on the outskirts
    ridge = np.clip(sum(np.exp(-(((lon - x) ** 2 + (lat - y) ** 2) / (2 * s ** 2))) for x, y, s in RIDGE), 0, 1)
    river_lon = 77.22 + 0.13 * (28.9 - lat)                              # rough Yamuna course
    river = np.exp(-(((lon - river_lon) / 0.012) ** 2)) * (lat > 28.45)
    low = np.exp(-(((lon - river_lon) / 0.05) ** 2)) * (lat > 28.45)

    built = np.clip(6 + 82 * urban * (1 - 0.55 * ridge) + rng.normal(0, 5, n), 1, 97)
    tree = np.clip(2.5 + 40 * ridge + 6 * (1 - urban) * rng.random(n) + 3 * urban * rng.random(n), 0, 70)
    grass = rng.uniform(1.5, 6, n)
    shrub = rng.uniform(0.5, 4, n) + 6 * ridge
    water = np.clip(32 * river + rng.uniform(0, 0.8, n), 0, 90)
    crop = np.clip(58 * (1 - urban) ** 1.6 * (1 - ridge) + rng.normal(0, 4, n), 0, 90)
    bare = rng.uniform(0.5, 3, n)
    tot = built + tree + grass + shrub + water + crop + bare
    k = np.where(tot > 100, 100 / tot, 1.0)                              # keep the shares physically possible
    built, tree, grass, shrub, water, crop, bare = [a * k for a in (built, tree, grass, shrub, water, crop, bare)]
    green = tree + grass + shrub
    lst = 41.0 + 0.075 * built - 0.09 * green + 0.045 * crop - 0.05 * water + rng.normal(0, 0.5, n)
    return pd.DataFrame({
        "lst_c": lst, "ndvi": np.clip(0.07 + 0.0065 * green - 0.0009 * built + rng.normal(0, 0.015, n), -0.05, 0.75),
        "ndbi": np.clip(-0.16 + 0.0042 * built + rng.normal(0, 0.01, n), -0.4, 0.4), "n_obs": rng.integers(9, 15, n),
        "built_pct": built, "tree_pct": tree, "shrub_pct": shrub, "grass_pct": grass, "crop_pct": crop,
        "bare_pct": bare, "water_pct": water,
        "elev_m": 218 - 15 * low + 62 * ridge + (lat - 28.6) * -8 + rng.normal(0, 1.5, n),
        "slope_deg": np.clip(0.5 + 4.5 * ridge + np.abs(rng.normal(0, 0.4, n)), 0, 12),
    }), urban


def population(urban, area_km2, rng):
    dens = (700 + 34000 * urban ** 1.2) * rng.lognormal(0, 0.25, len(urban))
    pop = dens * area_km2
    return pop * TOTAL_POP / pop.sum()


def main():
    ward_file = C.DATA_DIR / "raw" / "delhi_wards.geojson"
    wards = load_wards(ward_file)
    out = C.DATA_DIR / "demo"
    out.mkdir(parents=True, exist_ok=True)

    # wards
    rng = np.random.default_rng(20260129)
    cen = wards.to_crs(C.CRS_UTM).geometry.centroid
    cen_ll = shapely.points(cen.x, cen.y)
    from pyproj import Transformer
    lon, lat = Transformer.from_crs(C.CRS_UTM, C.CRS_GEO, always_xy=True).transform(cen.x.to_numpy(), cen.y.to_numpy())
    wf, wurb = field(lon, lat, rng)
    w_area = wards.to_crs(C.CRS_UTM).area.to_numpy() / 1e6
    wdf = pd.concat([pd.DataFrame({"zone_id": wards["zone_id"].values}), wf], axis=1)[C.INDEX_COLS]
    wpop = pd.DataFrame({"zone_id": wards["zone_id"].values, "pop": population(wurb, w_area, rng).round(1)})

    # 1 km grid clipped to the ward union, same >=40 % rule as the real pipeline
    city = wards.to_crs(C.CRS_UTM).geometry.union_all()
    minx, miny, maxx, maxy = city.bounds
    cells = []
    for ix in range(int(minx // 1000), int(maxx // 1000) + 1):
        for iy in range(int(miny // 1000), int(maxy // 1000) + 1):
            frac = box(ix * 1000, iy * 1000, (ix + 1) * 1000, (iy + 1) * 1000).intersection(city).area / 1e6
            if frac >= C.GRID_MIN_COVER:
                cells.append((ix, iy))
    ix, iy = np.array([c[0] for c in cells]), np.array([c[1] for c in cells])
    glon, glat = Transformer.from_crs(C.CRS_UTM, C.CRS_GEO, always_xy=True).transform((ix + 0.5) * 1000, (iy + 0.5) * 1000)
    gf, gurb = field(glon, glat, np.random.default_rng(20260130))
    gdf = pd.concat([pd.DataFrame({"zone_id": [grid_zone_id(a, b) for a, b in cells], "ix": ix, "iy": iy}), gf], axis=1)[C.INDEX_COLS + ["ix", "iy"]]
    grid = build_grid(gdf[["zone_id", "ix", "iy"]], wards)
    g_area = grid.to_crs(C.CRS_UTM).area.to_numpy() / 1e6
    gurb_by_id = dict(zip(gdf["zone_id"], gurb))
    gpop = pd.DataFrame({"zone_id": grid["zone_id"].to_numpy(),
                         "pop": population(np.array([gurb_by_id[z] for z in grid["zone_id"]]), g_area, np.random.default_rng(7)).round(1)})

    wdf.round(4).to_csv(out / "wards_indices.csv", index=False)
    gdf.round(4).to_csv(out / "grid_indices.csv", index=False)
    wpop.to_csv(out / "population_wards.csv", index=False)
    gpop.to_csv(out / "population_grid.csv", index=False)
    meta = {"synthetic": True, "warning": C.DEMO_WARNING,
            "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "n_wards": len(wards), "wards_sha1": wards_fingerprint(wards), "landsat_scene_count": 0,
            "sources": [{"name": "SYNTHETIC DEMO DATA - NOT SATELLITE MEASUREMENTS", "used_for": "UI / integration testing only",
                         "via": "scripts/make_demo_data.py"},
                        {"name": "Delhi MCD ward boundaries (real)", "used_for": "zones", "via": "GSDL Delhi / OpenCity"}]}
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"Wrote SYNTHETIC demo data to {out}: {len(wdf)} wards, {len(gdf)} grid cells. Real data: python scripts/fetch_all.py")


if __name__ == "__main__":
    main()
