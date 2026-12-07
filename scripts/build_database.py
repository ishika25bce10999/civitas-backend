#!/usr/bin/env python
"""Build data/civitas.db (team SQLite schema) from the REAL analysis. Rows are is_synthetic=0 for real data and 1 if the API is on the demo set.
Run after fetch_satellite.py (and optionally fetch_osm.py)."""
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from civitas import config as C                      # noqa: E402
from civitas import recommendations                  # noqa: E402
from civitas.engine import Engine                    # noqa: E402

PRIO = {"critical": "Critical", "high": "High", "moderate": "Medium", "opportunity": "Low"}


def nn(v):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return None
    return v.item() if hasattr(v, "item") else v


def build(data_dir=C.DATA_DIR, db_path=None, layer_name=None):
    e = Engine(data_dir)
    if not e.ready:
        sys.exit(e.problem)
    lyr = e.layers.get(layer_name or "grid") or e.layers["wards"]
    db_path = Path(db_path or Path(data_dir) / "civitas.db")
    db_path.unlink(missing_ok=True)
    con = sqlite3.connect(db_path)
    con.executescript((C.ROOT / "database" / "sqlite_schema.sql").read_text())
    syn = 1 if e.synthetic else 0
    src = ("SYNTHETIC DEMO DATA (not satellite)" if e.synthetic else
           "Landsat 8/9 + ESA WorldCover 2021 + Copernicus DEM" + (" + OpenStreetMap" if e.facilities is not None else ""))
    con.execute("INSERT INTO projects(project_id,name,planning_mode,city_name,state_name,description) VALUES(?,?,?,?,?,?)",
                ("CIVITAS-DELHI", "CIVITAS Delhi", "urban_regeneration", "Delhi", "Delhi",
                 ("SYNTHETIC DEMO analysis - not real data. " if e.synthetic else "Real satellite-derived analysis for Delhi. ") + C.DISCLAIMER))
    con.execute("INSERT INTO study_areas(area_id,project_id,area_name,area_type,crs) VALUES(?,?,?,?,?)",
                ("AREA-DELHI", "CIVITAS-DELHI", "National Capital Territory of Delhi", "existing_city", "EPSG:4326"))
    df = lyr.df
    from shapely.geometry import mapping
    import shapely
    for _, r in df.iterrows():
        geom = json.dumps(mapping(shapely.set_precision(r["geometry"], 1e-5)))
        con.execute("INSERT INTO grid_cells VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (r["grid_id"], "AREA-DELHI", geom, nn(round(r["heat_score"], 3)), nn(round(r["vegetation_score"], 3)),
                     nn(round(r["builtup_score"], 3)), None, nn(None if np.isnan(r["access_score"]) else round(r["access_score"], 3)),
                     int(bool(r["protected"])), src + f" | protected:{r['protected_source']}", syn))
        con.execute("INSERT INTO risk_assessments(grid_id,climate_vulnerability,risk_level,suitability_score,risk_colour) VALUES(?,?,?,?,?)",
                    (r["grid_id"], int(r["climate_vulnerability"]), r["risk_band"], round(float(r["suitability_score"]), 3), r["risk_colour_name"]))
        for rec in recommendations.for_zone(r):
            con.execute("INSERT INTO planning_recommendations VALUES(?,?,?,?,?,?,?)",
                        (f"REC-{r['grid_id']}-{rec['parameter']}", r["grid_id"], PRIO.get(rec["level"], "Low"),
                         rec["parameter"], rec["evidence"], rec["recommendation"], "proposed"))
    if e.facilities is not None:
        for _, f in e.facilities.iterrows():
            con.execute("INSERT OR IGNORE INTO facilities VALUES(?,?,?,?,?,?,?,0)",
                        (f["facility_id"], "AREA-DELHI", f["facility_type"], f["name"], f["latitude"], f["longitude"], f["source"]))
    res = lyr.scenario(preset="recommended")
    con.execute("INSERT INTO planning_scenarios VALUES('SCN-BASE','CIVITAS-DELHI','Baseline','baseline','Current conditions','{}',CURRENT_TIMESTAMP)")
    con.execute("INSERT INTO planning_scenarios VALUES('SCN-RECOMMENDED','CIVITAS-DELHI','CIVITAS recommended package','greening',?,?,CURRENT_TIMESTAMP)",
                ("Green up hot zones, thin densest zones (see civitas/config.py presets)", json.dumps({"n_changed_zones": res["n_changed_zones"]})))
    for k, unit in (("mean_lst_c", "degC"), ("mean_green_pct", "%"), ("mean_risk_score", "0-100")):
        con.execute("INSERT INTO scenario_metrics(scenario_id,metric_name,baseline_value,proposed_value,unit,note) VALUES(?,?,?,?,?,?)",
                    ("SCN-RECOMMENDED", k, res["summary_before"][k], res["summary_after"][k], unit,
                     "statistical estimate, not a physics simulation"))
    con.execute("INSERT INTO city_models VALUES('MODEL-OLD-2D','CIVITAS-DELHI','Existing Delhi analysis','existing_2d',?,?,1,CURRENT_TIMESTAMP)",
                ("data/processed/grid_cells.geojson", json.dumps({"format": "GeoJSON"})))
    con.commit(); con.close()
    # flat exports in the team's format
    gj = lyr.geojson("regeneration")
    (Path(data_dir) / "processed" / "grid_cells.geojson").write_text(json.dumps(gj))
    cols = ["grid_id", "heat_score", "vegetation_score", "builtup_score", "ventilation_score", "access_score", "protected",
            "climate_vulnerability", "risk_band", "risk_colour_name", "suitability_score"]
    df[cols].rename(columns={"risk_band": "risk_level", "risk_colour_name": "risk_colour"}).assign(is_synthetic=0) \
        .round(3).to_csv(Path(data_dir) / "processed" / "grid_cells.csv", index=False)
    print(f"Built {db_path}: {len(df)} cells ({lyr.name} layer), {e.facilities is not None and len(e.facilities) or 0} facilities")
    return db_path


if __name__ == "__main__":
    build()
