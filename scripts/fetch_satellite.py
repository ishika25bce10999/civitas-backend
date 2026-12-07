#!/usr/bin/env python
"""Download REAL satellite data for Delhi and write per-zone indices.

Sources (all free, no account/API key needed - Microsoft Planetary Computer, anonymous signing):
  * Landsat 8/9 Collection 2 Level-2  -> land-surface temperature, NDVI, NDBI   (USGS / NASA)
  * ESA WorldCover 2021 v200 (10 m)   -> built-up / tree / shrub / grass / crop / bare / water %
  * Copernicus DEM GLO-30             -> elevation, slope                       (ESA)
Zones: the 250 real MCD wards (2022 delimitation) in data/raw/delhi_wards.geojson, plus a 1 km grid.

Usage:
  python scripts/fetch_satellite.py --check      # test connection + count scenes, no download
  python scripts/fetch_satellite.py              # full run (~5-20 min)
Outputs: data/processed/wards_indices.csv, grid_indices.csv, meta.json
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from civitas import config as C                                   # noqa: E402
from civitas import zonal as Z                                    # noqa: E402
from civitas.zones import grid_zone_id, load_wards, wards_fingerprint  # noqa: E402

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
WC_CLASSES = {"tree_pct": 10, "shrub_pct": 20, "grass_pct": 30, "crop_pct": 40,
              "built_pct": 50, "bare_pct": 60, "water_pct": 80}


CACHE = Path(__file__).resolve().parents[1] / ".cache"


def cached(name, refresh, fn):
    """Run fn() once and keep the arrays in .cache so re-running with new wards takes seconds, not 20 minutes."""
    f = CACHE / f"{name}.npz"
    if f.exists() and not refresh:
        log(f"  using cached {name} ({f.name}); use --refresh to re-download")
        z = np.load(f, allow_pickle=False)
        return {k: z[k] for k in z.files}
    res = fn()
    CACHE.mkdir(exist_ok=True)
    np.savez_compressed(f, **res)
    return res


def log(*a):
    print(*a, flush=True)


def open_catalog():
    import planetary_computer as pc
    import pystac_client
    return pystac_client.Client.open(STAC, modifier=pc.sign_inplace)


def landsat_items(cat, bbox, years, cloud):
    items = []
    for y in years:
        rng = f"{y}-{C.HOT_SEASON[0]}/{y}-{C.HOT_SEASON[1]}"
        s = cat.search(collections=["landsat-c2-l2"], bbox=bbox, datetime=rng,
                       query={"eo:cloud_cover": {"lt": cloud}, "platform": {"in": ["landsat-8", "landsat-9"]},
                              "landsat:collection_category": {"in": ["T1"]}})
        got = list(s.items())
        log(f"  Landsat {rng}: {len(got)} scenes")
        items += got
    items.sort(key=lambda i: i.properties.get("eo:cloud_cover", 100))
    return items


def load_landsat(items, bbox):
    import odc.stac
    ds = odc.stac.load(items, bands=["red", "nir08", "swir16", "lwir11", "qa_pixel"], bbox=bbox,
                       crs=C.CRS_UTM, resolution=C.LANDSAT_RES_M, groupby="solar_day",
                       chunks={"x": 1024, "y": 1024}, resampling="nearest")
    qa = ds["qa_pixel"].astype("int32")
    bad = (qa & 0x1F) != 0                       # fill, dilated cloud, cirrus, cloud, cloud shadow
    ok = (~bad) & (ds["red"] > 0) & (ds["nir08"] > 0) & (ds["swir16"] > 0) & (ds["lwir11"] > 0)
    red = ds["red"].astype("float32") * 2.75e-5 - 0.2
    nir = ds["nir08"].astype("float32") * 2.75e-5 - 0.2
    swir = ds["swir16"].astype("float32") * 2.75e-5 - 0.2
    st = ds["lwir11"].astype("float32") * 0.00341802 + 149.0 - 273.15
    ok = ok & (st > 5) & (st < 75)
    ndvi = ((nir - red) / (nir + red)).where(ok)
    ndbi = ((swir - nir) / (swir + nir)).where(ok)
    st = st.where(ok)
    nobs = st.notnull().sum("time")
    def med(a):
        return a.chunk({"time": -1}).median("time", skipna=True).where(nobs >= C.MIN_VALID_OBS)
    log("  computing Landsat composites (downloads imagery; progress bar below)...")
    import dask
    from dask.diagnostics import ProgressBar
    with ProgressBar():      # one shared pass: each image is downloaded once, not once per output
        lst_a, ndvi_a, ndbi_a, nobs_a = dask.compute(med(st), med(ndvi), med(ndbi), nobs)
    out = {"lst_c": lst_a.values, "ndvi": ndvi_a.values, "ndbi": ndbi_a.values, "n_obs": nobs_a.values}
    return out, ds["x"].values, ds["y"].values


def load_worldcover(cat, bbox):
    import odc.stac
    items = list(cat.search(collections=["esa-worldcover"], bbox=bbox, datetime="2021-01-01/2021-12-31").items())
    log(f"  WorldCover tiles: {len(items)}")
    if not items:
        raise RuntimeError("No WorldCover items found")
    ds = odc.stac.load(items, bands=["map"], bbox=bbox, crs=C.CRS_UTM, resolution=C.WORLDCOVER_RES_M,
                       chunks={"x": 2048, "y": 2048}, resampling="nearest")
    m = ds["map"]
    m = m.max("time") if "time" in m.dims else m
    return m.compute().values.astype("int16"), ds["x"].values, ds["y"].values


def load_dem(cat, bbox):
    import odc.stac
    items = list(cat.search(collections=["cop-dem-glo-30"], bbox=bbox).items())
    log(f"  DEM tiles: {len(items)}")
    if not items:
        raise RuntimeError("No DEM items found")
    ds = odc.stac.load(items, bands=["data"], bbox=bbox, crs=C.CRS_UTM, resolution=C.LANDSAT_RES_M,
                       chunks={"x": 1024, "y": 1024}, resampling="bilinear")
    d = ds["data"]
    d = d.max("time") if "time" in d.dims else d
    return d.compute().values.astype("float32"), ds["x"].values, ds["y"].values


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="only test connectivity and count scenes")
    ap.add_argument("--years", nargs="+", type=int, default=list(C.DEFAULT_YEARS))
    ap.add_argument("--cloud", type=int, default=C.MAX_CLOUD, help="max scene cloud cover %%")
    ap.add_argument("--max-scenes", type=int, default=30, help="use only the N clearest scenes (speed)")
    ap.add_argument("--refresh", action="store_true", help="ignore cached rasters and download again")
    ap.add_argument("--out", default=str(C.DATA_DIR / "processed"))
    a = ap.parse_args()

    ward_file = C.DATA_DIR / "raw" / "delhi_wards.geojson"
    wards = load_wards(ward_file)
    wu = wards.to_crs(C.CRS_UTM)
    bbox = [float(x) for x in wards.total_bounds]
    log(f"Delhi: {len(wards)} wards, bbox {bbox}")
    have_cache = (not a.refresh) and all((CACHE / f"{n}.npz").exists() for n in ("landsat", "dem", "worldcover"))
    cat, items = None, []
    if have_cache and not a.check:
        log("All three rasters are cached in .cache/ - no internet needed; only the zonal statistics are recomputed "
            "(use --refresh to download again).")
    else:
        cat = open_catalog()
        log("Searching Landsat...")
        items = landsat_items(cat, bbox, a.years, a.cloud)
    if a.check:
        for coll in ("esa-worldcover", "cop-dem-glo-30"):
            n = len(list(cat.search(collections=[coll], bbox=bbox).items()))
            log(f"  {coll}: {n} items")
        log("Connection OK." if items else "Connected, but no Landsat scenes matched - widen --years/--cloud.")
        return
    if not items and not have_cache:
        sys.exit("No Landsat scenes found; try more --years or higher --cloud.")
    items = items[: a.max_scenes]
    if items:
        log(f"Using the {len(items)} clearest Landsat scenes")

    # ---- Landsat grid (30 m): LST / NDVI / NDBI ----
    log("Landsat...")
    def _ls():
        d, x, y = load_landsat(items, bbox)
        return {**d, "xs": x, "ys": y}
    ls = cached("landsat", a.refresh, _ls)
    xs, ys = ls.pop("xs"), ls.pop("ys")
    w_lab = Z.rasterize_zones(list(wu.geometry), xs, ys)
    keys = Z.cell_keys(xs, ys, C.GRID_CELL_M)
    inside = w_lab > 0
    uk, counts = np.unique(keys[inside], return_counts=True)
    full = (C.GRID_CELL_M / C.LANDSAT_RES_M) ** 2
    kept = uk[counts >= C.GRID_MIN_COVER * full]
    log(f"  grid cells kept: {len(kept)}")
    g_lab = Z.grid_labels(keys, inside, kept)
    nW, nG = len(wards), len(kept)

    def stats(lab, n, arrays):
        return {k: Z.zonal_mean(lab, v, n) for k, v in arrays.items()}

    ls_w = stats(w_lab, nW, ls)
    ls_g = stats(g_lab, nG, ls)

    # ---- DEM ----
    log("Elevation...")
    def _dem():
        d, x, y = load_dem(cat, bbox)
        return {"dem": d, "xs": x, "ys": y}
    z = cached("dem", a.refresh, _dem)
    dem, dx, dy = z["dem"], z["xs"], z["ys"]
    dem_arrays = {"elev_m": dem, "slope_deg": Z.slope_degrees(dem, C.LANDSAT_RES_M)}
    dw = Z.rasterize_zones(list(wu.geometry), dx, dy)
    dk = Z.cell_keys(dx, dy, C.GRID_CELL_M)
    dg = Z.grid_labels(dk, dw > 0, kept)
    dem_w, dem_g = stats(dw, nW, dem_arrays), stats(dg, nG, dem_arrays)

    # ---- WorldCover (10 m) ----
    log("Land cover...")
    def _wc():
        d, x, y = load_worldcover(cat, bbox)
        return {"wc": d, "xs": x, "ys": y}
    z = cached("worldcover", a.refresh, _wc)
    wc, wx, wy = z["wc"], z["xs"], z["ys"]
    ww = Z.rasterize_zones(list(wu.geometry), wx, wy)
    wk = Z.cell_keys(wx, wy, C.GRID_CELL_M)
    wg = Z.grid_labels(wk, ww > 0, kept)
    wc_w = Z.zonal_class_pct(ww, wc, WC_CLASSES, nW, nodata=0)
    wc_g = Z.zonal_class_pct(wg, wc, WC_CLASSES, nG, nodata=0)

    # ---- write ----
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cols = [c for c in C.INDEX_COLS if c != "zone_id"]
    wdf = pd.DataFrame({"zone_id": wards["zone_id"].values, **ls_w, **dem_w, **wc_w})[C.INDEX_COLS]
    ix, iy = Z.split_key(kept)
    gdf = pd.DataFrame({"zone_id": [grid_zone_id(i, j) for i, j in zip(ix, iy)], "ix": ix, "iy": iy,
                        **ls_g, **dem_g, **wc_g})[C.INDEX_COLS + ["ix", "iy"]]
    wdf.round(4).to_csv(out / "wards_indices.csv", index=False)
    gdf.round(4).to_csv(out / "grid_indices.csv", index=False)
    meta = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "synthetic": False, "n_wards": len(wards), "wards_sha1": wards_fingerprint(wards),
        "years": a.years, "season": f"{C.HOT_SEASON[0]} to {C.HOT_SEASON[1]}", "max_cloud_pct": a.cloud,
        "landsat_scene_count": len(items) if items else None, "landsat_scene_ids": sorted(i.id for i in items),
        "rasters": "recomputed from the cached rasters in .cache/ (downloaded earlier from Planetary Computer)" if not items else "downloaded now",
        "sources": [
            {"name": "Landsat 8/9 Collection 2 Level-2 (USGS)", "used_for": "land-surface temperature, NDVI, NDBI",
             "via": "Microsoft Planetary Computer"},
            {"name": "ESA WorldCover 2021 v200", "used_for": "land-cover percentages", "via": "Microsoft Planetary Computer"},
            {"name": "Copernicus DEM GLO-30", "used_for": "elevation and slope (surface model)", "via": "Microsoft Planetary Computer"},
            {"name": "Delhi MCD ward boundaries (data/raw/delhi_wards.geojson - see data/raw/README.md)", "used_for": "zones", "via": "GSDL Delhi / OpenCity"},
        ],
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    log(f"Done. wards: {wdf['lst_c'].notna().sum()}/{nW} with valid LST; grid cells: {len(gdf)}")
    log(f"Mean LST (wards): {np.nanmean(wdf['lst_c']):.1f} C, built-up: {np.nanmean(wdf['built_pct']):.1f}%")
    log("Next: python scripts/verify_data.py")


if __name__ == "__main__":
    main()
