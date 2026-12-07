#!/usr/bin/env python
"""Sanity-check the fetched data before you demo it. Flags anything physically implausible."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from civitas import config as C   # noqa: E402

proc = C.DATA_DIR / "processed"
ok = True
for name in ("wards_indices.csv", "grid_indices.csv"):
    p = proc / name
    if not p.exists():
        print(f"MISSING {p}"); ok = False; continue
    d = pd.read_csv(p)
    print(f"\n== {name}: {len(d)} zones, {d['lst_c'].isna().sum()} without valid LST")
    print(d[["lst_c", "ndvi", "built_pct", "tree_pct", "grass_pct", "water_pct", "elev_m", "slope_deg"]].describe().loc[["mean", "min", "max"]].round(2).to_string())
    checks = {
        "LST between 25 and 65 C": d["lst_c"].dropna().between(25, 65).all(),
        "mean LST between 35 and 55 C (pre-monsoon day)": 35 <= d["lst_c"].mean() <= 55,
        "land-cover % each within 0-100": d[[c for c in d if c.endswith("_pct")]].dropna().apply(lambda s: s.between(0, 100).all()).all(),
        "Delhi elevation 150-400 m": d["elev_m"].dropna().between(150, 400).all(),
        "tree cover correlates negatively with LST (trees cool)": d["tree_pct"].corr(d["lst_c"]) < 0,
        "NDVI correlates negatively with LST": d["ndvi"].corr(d["lst_c"]) < 0,
        "green and LST negatively correlated": (d[["tree_pct", "shrub_pct", "grass_pct"]].sum(axis=1)).corr(d["lst_c"]) < 0,
    }
    print("INFO correlation with LST: " + ", ".join(f"{c}={d[c].corr(d['lst_c']):+.2f}" for c in ("built_pct", "tree_pct", "crop_pct", "bare_pct", "water_pct")))
    print("INFO built-up can correlate weakly/negatively in a dry season: hot harvested cropland dominates the outskirts.")
    for k, v in checks.items():
        print(("PASS  " if v else "FAIL  ") + k); ok &= bool(v)
for lab, f in (("wards", "population_wards.csv"), ("grid", "population_grid.csv")):
    pp = proc / f
    if pp.exists():
        t = pd.read_csv(pp)["pop"].sum()
        good = 12e6 <= t <= 30e6
        print(("PASS  " if good else "FAIL  ") + f"population ({lab}) total {t:,.0f} is within 12-30 million (Delhi order of magnitude)"); ok &= bool(good)
    else:
        print(f"NOTE  {f} not found - run scripts/fetch_population.py")
print("\nALL CHECKS PASSED" if ok else "\nSOME CHECKS FAILED - inspect before presenting")
sys.exit(0 if ok else 1)
