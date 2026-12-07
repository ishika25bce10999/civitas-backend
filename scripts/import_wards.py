#!/usr/bin/env python
"""Convert the official 2022-delimitation Delhi ward file (KML / GeoJSON / Shapefile / Esri-JSON .json) into data/raw/delhi_wards.geojson.
Source: https://data.opencity.in/dataset/delhi-wards-information  (2022 Delimitation Ward and Zone Maps, from GSDL Delhi)

  python scripts/import_wards.py "C:\\path\\to\\file.kml"      # or  data\\raw\\delhi_wards_2022_esri.json
The old file is kept as data/raw/delhi_wards_2012.geojson. It prints what it found - READ the output."""
import re
import shutil
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyogrio
import shapely

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from civitas import config as C   # noqa: E402

NAME_CANDS = ["Ward_Name", "WARD_NAME", "ward_name", "WardName", "Name", "name", "NAME"]
NO_CANDS = ["Ward_No", "WARD_NO", "ward_no", "WardNo", "Ward_Number", "WARD_NUM", "ward_num", "code", "Code", "CODE", "No", "ID"]


def read_all_layers(path):
    out = {}
    for name, _ in pyogrio.list_layers(path):
        try:
            g = gpd.read_file(path, layer=name)
        except Exception as e:                                   # noqa: BLE001
            print(f"  layer {name!r}: cannot read ({e})"); continue
        poly = g[g.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
        print(f"  layer {name!r}: {len(g)} features, {len(poly)} polygons, columns: {[c for c in g.columns if c != 'geometry']}")
        out[name] = poly
    return out


def pick(cols, cands):
    for c in cands:
        if c in cols:
            return c
    return None


def convert(path, out_path=None, expected=250):
    layers = read_all_layers(path)
    if not layers:
        sys.exit("No readable polygon layers found.")
    name, g = min(layers.items(), key=lambda kv: abs(len(kv[1]) - expected))
    print(f"\nUsing layer {name!r} with {len(g)} polygons (expected about {expected}).")
    if abs(len(g) - expected) > 15:
        print("WARNING: polygon count is far from 250 - this may be the wrong layer/file. Check before using it.")
    g = g.to_crs(C.CRS_GEO)
    g["geometry"] = shapely.force_2d(shapely.make_valid(g.geometry.values))
    ncol, wcol = pick(g.columns, NAME_CANDS), pick(g.columns, NO_CANDS)
    names = g[ncol].astype(str) if ncol else g.index.astype(str)
    if wcol:
        nums = g[wcol].astype(str)
    else:                                                        # ward number often sits inside the name
        nums = names.map(lambda t: (re.findall(r"\d+", t) or [None])[0])
    res = gpd.GeoDataFrame({"Ward_Name": names.str.strip().values, "Ward_No": nums.values}, geometry=g.geometry.values, crs=C.CRS_GEO)
    key = pd.to_numeric(res["Ward_No"], errors="coerce")
    if key.notna().all():                                        # stable ids: zone W001 == ward no. 1, W250 == ward no. 250
        res = res.assign(_k=key.values).sort_values("_k", kind="stable").drop(columns="_k").reset_index(drop=True)
        print("sorted by ward number (zone_id W001 = ward 1)")
    area = res.to_crs(C.CRS_UTM).area.sum() / 1e6
    print(f"name column: {ncol!r}, number column: {wcol!r}; total area {area:,.0f} km2 (Delhi is about 1,480 km2)")
    print(res.drop(columns="geometry").head(6).to_string())
    out_path = Path(out_path or C.DATA_DIR / "raw" / "delhi_wards.geojson")
    if out_path.exists():
        bak = out_path.with_name("delhi_wards_2012.geojson")
        if not bak.exists():
            shutil.copy(out_path, bak)
    res.to_file(out_path, driver="GeoJSON", COORDINATE_PRECISION=6)
    print(f"\nWrote {out_path}  ({len(res)} wards).  NEXT: python scripts/fetch_satellite.py  (ward statistics must be recomputed)")
    return res


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    convert(sys.argv[1])
