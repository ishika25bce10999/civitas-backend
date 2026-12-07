#!/usr/bin/env python
"""Turn saved Overpass/OpenStreetMap JSON responses into data/processed/facilities.csv (+ osm_coverage.json).

Why this exists: `fetch_osm.py` asks Overpass for Delhi in several tiles; on a flaky network some tiles succeed and
others come back empty. osmnx keeps every answer it received as a .json file in its `cache/` folder, so nothing that
was downloaded is lost. This script re-uses those files - no internet needed:

    python scripts/import_osm_cache.py                    # looks in ./cache and data/raw/osm_cache
    python scripts/import_osm_cache.py path\\to\\folder    # or give the folder with the .json files

It keeps hospitals (amenity=hospital) and schools (amenity=school) found inside Delhi's ward boundary, de-duplicates
tiles that overlap, and checks coverage: Delhi's bounding box is cut into 4 quadrants (the way osmnx tiles it) and a
facility type is only trusted for the accessibility score if EVERY quadrant that has real Delhi land contains a plausible share of it
(at least 5 and at least 10% of the best quadrant - this catches a quadrant that only got an edge sliver of a neighbouring tile).
A type found in only some quadrants is still listed by /api/facilities, but is marked partial and left out of
`access_score` (it would make the uncovered half of Delhi look far from services).

Types not present in the files (parks, transit, fire, police, protected land) stay missing until fetch_osm.py succeeds."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import Point, box

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from civitas import config as C                                  # noqa: E402
from civitas.zones import load_wards                              # noqa: E402

AMENITY_TO_TYPE = {"hospital": "hospital", "school": "school"}
MIN_PER_QUADRANT = 5
MIN_SHARE_OF_BEST = 0.10      # a quadrant with < 10% of the best quadrant's count is treated as not covered (an edge sliver of a neighbouring tile)
MIN_QUADRANT_LAND_KM2 = 50.0


def read_elements(folder: Path):
    els, files = {}, []
    for f in sorted(folder.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(d, dict) or not d.get("elements"):
            continue                                              # empty / failed tile
        files.append(f.name)
        for e in d["elements"]:
            els[(e["type"], e["id"])] = e                        # same object in overlapping tiles -> one entry
    return els, files


def point_of(e, els):
    """A representative point for a node / way / relation."""
    if e["type"] == "node":
        return e["lon"], e["lat"]
    if e["type"] == "way":
        pts = [(els[("node", n)]["lon"], els[("node", n)]["lat"]) for n in e.get("nodes", []) if ("node", n) in els]
    else:
        pts = []
        for m in e.get("members", []):
            w = els.get((m["type"], m["ref"]))
            if w and w["type"] == "way":
                pts += [(els[("node", n)]["lon"], els[("node", n)]["lat"]) for n in w.get("nodes", []) if ("node", n) in els]
    if not pts:
        return None
    a = np.array(pts)
    return float(a[:, 0].mean()), float(a[:, 1].mean())


def build(folder: Path, data_dir: Path = C.DATA_DIR):
    els, files = read_elements(folder)
    if not els:
        sys.exit(f"No non-empty Overpass .json files found in {folder}")
    wards = load_wards(data_dir / "raw" / "delhi_wards.geojson")
    city = wards.geometry.union_all()
    rows = []
    for (typ, i), e in els.items():
        tags = e.get("tags") or {}
        ftype = AMENITY_TO_TYPE.get(tags.get("amenity"))
        if not ftype:
            continue
        name = tags.get("name") if isinstance(tags.get("name"), str) else f"Unnamed {ftype}"
        if "entrance" in name.lower():                            # a mapped door of a school, not a second school
            continue
        p = point_of(e, els)
        if p is None or not city.contains(Point(*p)):
            continue
        rows.append({"facility_id": f"OSM-{ftype}-{typ}{i}", "facility_type": ftype, "name": name,
                     "latitude": p[1], "longitude": p[0], "source": "OpenStreetMap"})
    fac = pd.DataFrame(rows).drop_duplicates("facility_id").sort_values(["facility_type", "facility_id"]).reset_index(drop=True)

    # ---- coverage check: 2 x 2 quadrants of the Delhi bounding box ----
    minx, miny, maxx, maxy = city.bounds
    mx, my = (minx + maxx) / 2, (miny + maxy) / 2
    quads = {"south-west": (minx, miny, mx, my), "south-east": (mx, miny, maxx, my),
             "north-west": (minx, my, mx, maxy), "north-east": (mx, my, maxx, maxy)}
    utm = lambda g: gpd.GeoSeries([g], crs=C.CRS_GEO).to_crs(C.CRS_UTM).iloc[0]
    utm_city = utm(city)
    land = {q: utm(box(*b)).intersection(utm_city).area / 1e6 for q, b in quads.items()}
    need = [q for q, a in land.items() if a >= MIN_QUADRANT_LAND_KM2]
    complete, partial = [], {}
    for t in sorted(fac["facility_type"].unique()):
        f = fac[fac["facility_type"] == t]
        counts = {q: int(((f["longitude"] >= b[0]) & (f["longitude"] <= b[2]) & (f["latitude"] >= b[1]) & (f["latitude"] <= b[3])).sum())
                  for q, b in quads.items()}
        top = max(counts.values())
        missing = [q for q in need if counts[q] < max(MIN_PER_QUADRANT, MIN_SHARE_OF_BEST * top)]
        if missing:
            partial[t] = {"missing_quadrants": missing, "counts": counts}
        else:
            complete.append(t)

    out = data_dir / "processed"
    out.mkdir(parents=True, exist_ok=True)
    fac.to_csv(out / "facilities.csv", index=False)
    cov = {"source": "import_osm_cache.py", "files_used": files, "complete_types": complete, "partial_types": partial,
           "note": "complete types feed access_score; partial types are listed but not scored. Run fetch_osm.py for the rest."}
    (out / "osm_coverage.json").write_text(json.dumps(cov, indent=2))
    print(f"{len(files)} non-empty Overpass files, {len(els)} OSM elements -> {len(fac)} facilities inside Delhi")
    print(fac["facility_type"].value_counts().to_string())
    print("complete (used for access_score):", complete or "none")
    for t, v in partial.items():
        print(f"PARTIAL {t}: no/few results in {v['missing_quadrants']} -> not used for access_score; its tiles failed or are not uploaded yet")
    return fac, cov


def main():
    if len(sys.argv) > 1:
        folders = [Path(sys.argv[1])]
    else:
        folders = [p for p in (Path("cache"), C.DATA_DIR / "raw" / "osm_cache") if p.exists()]
    if not folders:
        sys.exit("Give the folder that holds the Overpass .json files, e.g.  python scripts/import_osm_cache.py cache")
    build(folders[0])


if __name__ == "__main__":
    main()
