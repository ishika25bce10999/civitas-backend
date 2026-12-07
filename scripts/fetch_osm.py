#!/usr/bin/env python
"""Download REAL facilities and protected/forest land for Delhi from OpenStreetMap (via osmnx/Overpass).
Writes data/processed/facilities.csv and protected_areas.geojson.  Needs internet, no key.
Note: OSM completeness varies - say so in your presentation."""
import sys
import json
import time
from pathlib import Path

import geopandas as gpd
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from civitas import config as C                      # noqa: E402
from civitas.zones import load_wards                 # noqa: E402

FAC = {
    "hospital": {"amenity": "hospital"},
    "school": {"amenity": "school"},
    "fire_station": {"amenity": "fire_station"},
    "police_station": {"amenity": "police"},
    "park": {"leisure": "park"},
    "public_transport_hub": {"railway": "station", "amenity": "bus_station"},
}
PROTECTED = {"boundary": "protected_area", "leisure": "nature_reserve", "landuse": "forest", "natural": "wood"}


MIRRORS = ["https://overpass-api.de/api/interpreter",
           "https://overpass.private.coffee/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter",
           "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
           "https://overpass.osm.ch/api/interpreter"]
ROUNDS = 3            # go through all mirrors this many times (they are often just busy)


def features(bbox, tags):
    """Try each Overpass mirror until one answers; the working one is remembered for the next call."""
    import osmnx as ox
    ox.settings.requests_timeout = 240
    try:
        ox.settings.overpass_rate_limit = False     # mirrors do not all expose the status endpoint
    except Exception:
        pass
    w, s, e, n = bbox
    last = None
    for rnd in range(ROUNDS):
        for url in list(MIRRORS):
            ox.settings.overpass_url = url
            try:
                try:
                    g = ox.features_from_bbox(bbox=(w, s, e, n), tags=tags)          # osmnx >= 2
                except TypeError:
                    g = ox.features_from_bbox(n, s, e, w, tags=tags)                 # osmnx 1.x
                MIRRORS.remove(url); MIRRORS.insert(0, url)
                return g
            except Exception as ex:                  # timeout, 429, 504 ... -> next mirror
                last = ex
                print(f"  {url} failed ({type(ex).__name__}); trying next mirror", flush=True)
        if rnd < ROUNDS - 1:
            print(f"  all mirrors busy; waiting 30 s then round {rnd + 2}/{ROUNDS}", flush=True)
            time.sleep(30)
    raise RuntimeError("All Overpass mirrors failed. Try a mobile hotspot / different network.") from last


def main():
    wards = load_wards(C.DATA_DIR / "raw" / "delhi_wards.geojson")
    city = wards.geometry.union_all()
    bbox = tuple(float(x) for x in wards.total_bounds)
    out = C.DATA_DIR / "processed"
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    for ftype, tags in FAC.items():
        print(f"fetching {ftype} ...", flush=True)
        g = features(bbox, tags)
        if g is None or g.empty:
            continue
        g = g.reset_index()
        pts = g.geometry.representative_point()
        for (_, r), pt in zip(g.iterrows(), pts):
            if not city.contains(pt):
                continue
            name = r.get("name") if isinstance(r.get("name"), str) else f"Unnamed {ftype.replace('_', ' ')}"
            rows.append({"facility_id": f"OSM-{ftype}-{r['element'] if 'element' in r else 'x'}{r['id'] if 'id' in r else ''}",
                         "facility_type": ftype, "name": name, "latitude": pt.y, "longitude": pt.x,
                         "source": "OpenStreetMap"})
    fac = pd.DataFrame(rows).drop_duplicates("facility_id")
    fac.to_csv(out / "facilities.csv", index=False)
    # a full fetch replaces any partial result written earlier by import_osm_cache.py
    (out / "osm_coverage.json").write_text(json.dumps({"source": "fetch_osm.py", "complete_types": sorted(fac["facility_type"].unique().tolist()),
                                                       "partial_types": {}}, indent=2))
    print("facilities:", fac["facility_type"].value_counts().to_dict())

    print("fetching protected / forest land ...", flush=True)
    pg = features(bbox, PROTECTED)
    pg = pg[pg.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
    pg = gpd.clip(pg[["geometry"]].reset_index(drop=True), wards.geometry.union_all())
    pg.to_file(out / "protected_areas.geojson", driver="GeoJSON")
    print("protected polygons:", len(pg), "| area km2:", round(pg.to_crs(C.CRS_UTM).area.sum() / 1e6, 1))


if __name__ == "__main__":
    main()
