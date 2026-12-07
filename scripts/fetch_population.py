#!/usr/bin/env python
"""Real population per zone from WorldPop (100 m, 2020 estimate, India) - no account needed.
Tries to read ONLY Delhi's window over HTTP; if the server refuses range reads (as data.worldpop.org often does),
it downloads the whole file once (~1.7 GB, resumable) into .cache/ and reads it locally.
  python scripts/fetch_population.py                       # remote read
  python scripts/fetch_population.py --tif C:\\path\\ind_ppp_2020.tif   # if you downloaded the file yourself
Run AFTER fetch_satellite.py (needs grid_indices.csv). Writes population_wards.csv / population_grid.csv."""
import argparse
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
import requests
from rasterio.errors import RasterioIOError
from rasterio.features import rasterize
from rasterio.windows import Window, from_bounds

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from civitas import config as C                       # noqa: E402
from civitas.zones import build_grid, load_wards      # noqa: E402

URL = "https://data.worldpop.org/GIS/Population/Global_2000_2020/2020/IND/ind_ppp_2020.tif"


def download(url, dest: Path, tries=20):
    """Resumable streaming download (HTTP Range resume if supported, otherwise restarts that attempt)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, tries + 1):
        have = part.stat().st_size if part.exists() else 0
        try:
            hdr = {"Range": f"bytes={have}-"} if have else {}
            with requests.get(url, stream=True, timeout=60, headers=hdr) as r:
                if r.status_code == 416:                      # already complete
                    break
                r.raise_for_status()
                if have and r.status_code != 206:             # server ignored Range -> start over
                    have = 0
                total = int(r.headers.get("Content-Length", 0)) + have
                mode = "ab" if have else "wb"
                done = have
                last = time.time()
                with open(part, mode) as f:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        f.write(chunk); done += len(chunk)
                        if time.time() - last > 5:
                            pct = f" ({done / total:.0%})" if total else ""
                            print(f"  downloaded {done / 1e6:,.0f} MB{pct}", flush=True); last = time.time()
            break
        except Exception as ex:                               # noqa: BLE001
            print(f"  download interrupted ({type(ex).__name__}); retry {attempt}/{tries} in 5 s", flush=True)
            time.sleep(5)
    else:
        sys.exit("Download kept failing. Download the file in a browser instead and run: python scripts/fetch_population.py --tif <path>")
    part.replace(dest)
    return dest


def read_window(src_path, wards):
    with rasterio.Env(GDAL_HTTP_MAX_RETRY="5", GDAL_HTTP_RETRY_DELAY="3", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                      CPL_VSIL_CURL_ALLOWED_EXTENSIONS=".tif", GDAL_HTTP_TIMEOUT="120"):
        with rasterio.open(src_path) as src:
            w, s, e, n = wards.total_bounds
            win = from_bounds(w, s, e, n, src.transform)
            win = Window(math.floor(win.col_off) - 1, math.floor(win.row_off) - 1,
                         math.ceil(win.width) + 3, math.ceil(win.height) + 3)
            arr = src.read(1, window=win, masked=True).astype("float64").filled(0.0)
            return arr, src.window_transform(win)


def zone_sums(geoms, arr, transform):
    lab = rasterize(((g, i + 1) for i, g in enumerate(geoms)), out_shape=arr.shape, transform=transform,
                    fill=0, dtype="int32")
    ok = lab > 0
    return np.bincount(lab[ok], weights=arr[ok], minlength=len(geoms) + 1)[1:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tif", default=None, help="local path to ind_ppp_2020.tif (optional)")
    a = ap.parse_args()
    wards = load_wards(C.DATA_DIR / "raw" / "delhi_wards.geojson")
    proc = C.DATA_DIR / "processed"
    if a.tif:
        print("Reading population window from", a.tif, flush=True)
        arr, tr = read_window(a.tif, wards)
    else:
        print("Reading population window from", URL, flush=True)
        try:
            arr, tr = read_window("/vsicurl/" + URL, wards)
        except RasterioIOError as ex:
            local = C.DATA_DIR.parent / ".cache" / "ind_ppp_2020.tif"
            print(f"Remote window read failed ({ex}).", flush=True)
            if not local.exists():
                print(f"Downloading the full file once to {local} (~1.7 GB; safe to Ctrl+C and re-run to resume) ...", flush=True)
                download(URL, local)
            arr, tr = read_window(str(local), wards)
    arr = np.where(arr < 0, 0.0, arr)
    print(f"window {arr.shape}, total people in window: {arr.sum():,.0f}")

    wsum = zone_sums(list(wards.geometry), arr, tr)
    pd.DataFrame({"zone_id": wards["zone_id"], "pop": wsum.round(1)}).to_csv(proc / "population_wards.csv", index=False)
    print(f"wards: {wsum.sum():,.0f} people across {len(wards)} wards")

    g_csv = proc / "grid_indices.csv"
    if g_csv.exists():
        gi = pd.read_csv(g_csv)
        grid = build_grid(gi[["zone_id", "ix", "iy"]], wards)
        gsum = zone_sums(list(grid.geometry), arr, tr)
        pd.DataFrame({"zone_id": grid["zone_id"].to_numpy(), "pop": gsum.round(1)}).to_csv(proc / "population_grid.csv", index=False)
        print(f"grid: {gsum.sum():,.0f} people across {len(grid)} cells")
    print("Done. Restart the API / rebuild the database to use population.")


if __name__ == "__main__":
    main()
