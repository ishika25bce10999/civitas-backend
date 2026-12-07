"""Tests use SYNTHETIC numbers on purpose (only to exercise the code paths) in a temp dir.
They never touch data/processed and nothing here ships as data."""
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from shapely.geometry import box  # noqa: E402

from civitas import zonal as Z  # noqa: E402
from civitas.zones import grid_zone_id, load_wards  # noqa: E402

# number of wards in data/raw/delhi_wards.geojson: 250 for the 2022 delimitation, 290 for the legacy DataMeet file
NW = len(load_wards(ROOT / "data" / "raw" / "delhi_wards.geojson"))


def synthetic_indices(ids, seed=0):
    rng = np.random.default_rng(seed)
    n = len(ids)
    built = rng.uniform(5, 95, n)
    tree = np.clip(rng.normal(12, 8, n) * (1 - built / 120), 0, 60)
    grass, shrub = rng.uniform(0, 5, n), rng.uniform(0, 3, n)
    water = np.where(rng.random(n) < 0.03, 30, rng.uniform(0, 2, n))
    lst = 38 + 0.08 * built - 0.10 * (tree + grass + shrub) + rng.normal(0, 0.6, n)
    return pd.DataFrame({"zone_id": ids, "lst_c": lst, "ndvi": 0.3 - built / 400, "ndbi": built / 300, "n_obs": 8,
                         "built_pct": built, "tree_pct": tree, "shrub_pct": shrub, "grass_pct": grass,
                         "crop_pct": rng.uniform(0, 30, n), "bare_pct": 2.0, "water_pct": water,
                         "elev_m": rng.uniform(205, 240, n), "slope_deg": rng.uniform(0, 3, n)})


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("civ")
    (d / "raw").mkdir(); (d / "processed").mkdir()
    shutil.copy(ROOT / "data" / "raw" / "delhi_wards.geojson", d / "raw")
    wards = load_wards(d / "raw" / "delhi_wards.geojson")
    synthetic_indices(wards["zone_id"].tolist()).to_csv(d / "processed" / "wards_indices.csv", index=False)
    ixs = [(x, y) for x in range(690, 745) for y in range(3145, 3200)]
    g = synthetic_indices([grid_zone_id(x, y) for x, y in ixs], seed=1)
    g["ix"], g["iy"] = [a for a, _ in ixs], [b for _, b in ixs]
    g.to_csv(d / "processed" / "grid_indices.csv", index=False)
    return d


# ---------------- zonal helpers ----------------
def test_zonal_mean_and_pct():
    lab = np.array([[1, 1, 2], [1, 0, 2]], dtype="int32")
    vals = np.array([[1., 3., 10.], [5., 99., np.nan]])
    assert np.allclose(Z.zonal_mean(lab, vals, 2), [3.0, 10.0])
    cls = np.array([[50, 10, 10], [50, 50, 0]])
    p = Z.zonal_class_pct(lab, cls, {"built": 50, "tree": 10}, 2, nodata=0)
    assert np.allclose(p["built"], [200 / 3, 0]) and np.allclose(p["tree"], [100 / 3, 100])


def test_rasterize_and_grid_labels():
    xs = np.arange(500, 3500, 100.0) + 50
    ys = np.arange(3500, 500, -100.0) - 50
    lab = Z.rasterize_zones([box(0, 0, 2000, 4000)], xs, ys)
    assert lab[:, 0].all() and not lab[:, -1].any()
    keys = Z.cell_keys(xs, ys, 1000)
    ix, iy = Z.split_key(keys[0, 0])
    assert (ix, iy) == (0, 3)
    kept = np.unique(keys[lab > 0])
    gl = Z.grid_labels(keys, lab > 0, kept)
    assert gl.max() == len(kept) and (gl[lab == 0] == 0).all()


def test_slope_flat_is_zero():
    assert np.allclose(Z.slope_degrees(np.full((5, 5), 210.0), 30), 0)


# ---------------- engine ----------------
def test_real_wards_loaded():
    w = load_wards(ROOT / "data" / "raw" / "delhi_wards.geojson")
    assert len(w) in (250, 290) and w["zone_id"].is_unique
    if len(w) == 250:                                  # 2022 delimitation, 250 MCD wards, sorted by ward number
        assert w["name"].is_unique
        assert w["zone_id"].iloc[0] == "W001" and str(w["ward_no"].iloc[0]) == "1" and str(w["ward_no"].iloc[-1]) == "250"
    assert w.geometry.is_valid.all() and not w.geometry.is_empty.any()


def test_engine_layers_and_classification(data_dir):
    from civitas.engine import Engine
    e = Engine(data_dir)
    assert e.ready and set(e.layers) == {"wards", "grid"}
    d = e.layer("wards").df
    assert len(d) == NW
    assert set(d["risk_level"]) <= {"suitable", "moderate", "high", "critical"}
    hot = d.loc[d["lst_c"].idxmax()]
    cold = d.loc[d["lst_c"].idxmin()]
    assert hot["heat_level"] == "critical" and cold["heat_level"] == "suitable"
    assert (d["risk_score"].between(0, 100)).all() and (d["suitability"].between(0, 100)).all()
    gj = e.layer("wards").geojson("new_city")
    assert gj["type"] == "FeatureCollection" and len(gj["features"]) == NW
    assert gj["features"][0]["properties"]["colour"].startswith("#")
    # hard exclusions respected
    assert not (d.loc[d["tree_pct"] >= 40, "site_level"] == "opportunity").any()
    assert not (d.loc[d["built_pct"] >= 60, "site_level"] == "opportunity").any()


def test_scenario_green_cools_and_is_comparable(data_dir):
    from civitas.engine import Engine
    lyr = Engine(data_dir).layer("wards")
    res = lyr.scenario(preset="recommended")
    assert res["n_changed_zones"] > 0
    assert res["temperature_model"]["cooling_per_pp_green_replacing_built_c"] < 0
    assert all(z["delta_lst_c"] <= 0 for z in res["changed_zones"])
    assert res["summary_after"]["mean_lst_c"] < res["summary_before"]["mean_lst_c"]
    assert res["summary_after"]["mean_green_pct"] > res["summary_before"]["mean_green_pct"]
    r2 = lyr.scenario(global_green_increase_pp=15, target_levels=["critical"])
    assert r2["n_changed_zones"] == lyr.df["heat_level"].eq("critical").sum()
    with pytest.raises(ValueError):
        lyr.scenario()


def test_recommendations_quote_numbers(data_dir):
    from civitas.engine import Engine
    items = Engine(data_dir).layer("wards").recommendations(limit=500)
    assert items and all(i["evidence"] for i in items)
    assert items[0]["priority"] == 1


# ---------------- API ----------------
def test_api(data_dir, monkeypatch):
    from fastapi.testclient import TestClient
    from civitas import api
    from civitas.engine import Engine
    monkeypatch.setattr(api, "_engine", Engine(data_dir))
    c = TestClient(api.app)
    assert c.get("/api/health").json()["status"] == "ok"
    assert len(c.get("/api/zones?layer=wards&mode=regeneration").json()["features"]) == NW
    assert c.get("/api/zones?layer=grid&mode=new_city").status_code == 200
    z = c.get("/api/zones/wards/W001").json()
    assert z["zone"]["zone_id"] == "W001" and "recommendations" in z
    assert c.get("/api/zones/wards/NOPE").status_code == 404
    assert c.get("/api/summary").json()["n_zones"] == NW
    assert c.get("/api/recommendations?level=critical&limit=5").status_code == 200
    r = c.post("/api/scenario", json={"preset": "recommended"})
    assert r.status_code == 200 and r.json()["n_changed_zones"] > 0
    assert c.post("/api/scenario", json={}).status_code == 422
    assert "CIVITAS" in c.get("/api/report").text


def test_api_503_without_data(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from civitas import api
    from civitas.engine import Engine
    (tmp_path / "raw").mkdir()
    shutil.copy(ROOT / "data" / "raw" / "delhi_wards.geojson", tmp_path / "raw")
    monkeypatch.setattr(api, "_engine", Engine(tmp_path))
    monkeypatch.setattr(api, "Engine", lambda: Engine(tmp_path))
    c = TestClient(api.app)
    r = c.get("/api/zones")
    assert r.status_code == 503 and "fetch_satellite" in r.json()["detail"]
    assert c.get("/api/health").json()["status"] == "data_not_ready"


def test_facilities_protected_and_database(data_dir, tmp_path):
    import shutil, sqlite3, json
    import geopandas as gpd
    from shapely.geometry import box as bx
    d = tmp_path / "d"; shutil.copytree(data_dir, d)
    rng = np.random.default_rng(3)
    types = ["hospital", "school", "park", "public_transport_hub", "fire_station", "police_station"]
    fac = pd.DataFrame({"facility_id": [f"F{i}" for i in range(120)], "facility_type": [types[i % 6] for i in range(120)],
                        "name": "synthetic", "latitude": rng.uniform(28.45, 28.85, 120),
                        "longitude": rng.uniform(76.9, 77.3, 120), "source": "test"})
    fac.to_csv(d / "processed" / "facilities.csv", index=False)
    gpd.GeoDataFrame(geometry=[bx(77.0, 28.5, 77.1, 28.6)], crs=4326).to_file(d / "processed" / "protected_areas.geojson", driver="GeoJSON")
    from civitas.engine import Engine
    lyr = Engine(d).layer("wards")
    assert lyr.df["access_score"].between(0, 1).all()
    assert lyr.df["protected"].any() and (lyr.df["protected_source"] == "osm").all()
    assert not (lyr.df.loc[lyr.df["protected"], "site_level"] == "opportunity").any()
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_database
    db = build_database.build(d, d / "t.db", "grid")
    con = sqlite3.connect(db)
    assert con.execute("select count(*) from grid_cells where is_synthetic=1").fetchone()[0] == 0
    assert con.execute("select count(*) from facilities").fetchone()[0] == 120
    assert con.execute("select count(*) from grid_cells").fetchone()[0] == con.execute("select count(*) from risk_assessments").fetchone()[0]
    assert set(r[0] for r in con.execute("select distinct risk_level from risk_assessments")) <= {"Low", "Moderate", "High", "Critical"}
    assert con.execute("select count(*) from scenario_metrics").fetchone()[0] == 3


def test_population_exposure(data_dir, tmp_path):
    import shutil
    from civitas.engine import Engine
    d = tmp_path / "p"; shutil.copytree(data_dir, d)
    w = pd.read_csv(d / "processed" / "wards_indices.csv")[["zone_id"]]
    rng = np.random.default_rng(5)
    w["pop"] = rng.uniform(1e3, 1e5, len(w))
    w.to_csv(d / "processed" / "population_wards.csv", index=False)
    base = Engine(data_dir).layer("wards"); lyr = Engine(d).layer("wards")
    assert lyr.ref["has_pop"] and not base.ref["has_pop"]
    s = lyr.summary()
    assert s["population"]["total"] == int(round(w["pop"].sum()))
    assert 0 <= s["population"]["share_in_high_or_critical_heat_pct"] <= 100
    dens = lyr.df.loc[lyr.df["site_level"] == "opportunity", "pop_density"]
    assert (dens <= lyr.ref["popd_excl"]).all()
    assert lyr.scenario(preset="recommended")["n_changed_zones"] > 0


# ---------------- regressions found in review ----------------
def test_scenario_green_is_fully_counted():
    """green_pct is re-derived as tree+shrub+grass, so +X pp of green must show up as +X pp (it used to show X/2)."""
    from civitas import analysis as A, scenario as S
    df = synthetic_indices([f"Z{i}" for i in range(200)])
    df["name"], df["protected"], df["protected_source"], df["pop_density"], df["area_km2"] = df["zone_id"], False, "proxy", np.nan, 5.0
    ref = A.fit_reference(df)
    z = df.sort_values("built_pct", ascending=False).zone_id.iloc[0]
    r = S.run(df, ref, {z: {"green_increase_pp": 10, "density_reduction_pct": 0}})["changed_zones"][0]
    assert r["green_after_pct"] - r["green_before_pct"] == pytest.approx(10, abs=0.02)
    assert r["built_before_pct"] - r["built_after_pct"] == pytest.approx(10, abs=0.02)
    r = S.run(df, ref, {z: {"green_increase_pp": 0, "density_reduction_pct": 20}})["changed_zones"][0]
    assert r["green_after_pct"] - r["green_before_pct"] == pytest.approx(r["built_before_pct"] - r["built_after_pct"], abs=0.02)


def test_stale_ward_statistics_are_refused(data_dir, tmp_path):
    """Indices computed for another ward map (e.g. 290 old wards vs 250 new ones) must not be attached to the current wards."""
    import json
    from civitas.engine import Engine
    d = tmp_path / "stale"; shutil.copytree(data_dir, d)
    w = pd.read_csv(d / "processed" / "wards_indices.csv")
    pd.concat([w, w.iloc[:40].assign(zone_id=[f"W{i:03d}" for i in range(NW + 1, NW + 41)])]).to_csv(d / "processed" / "wards_indices.csv", index=False)
    e = Engine(d)
    assert not e.ready and "different ward map" in e.problem
    d2 = tmp_path / "stale2"; shutil.copytree(data_dir, d2)
    (d2 / "processed" / "meta.json").write_text(json.dumps({"wards_sha1": "0123456789abcdef"}))
    assert not Engine(d2).ready


def test_demo_fallback_is_labelled_and_real_data_wins(data_dir, tmp_path, monkeypatch):
    from civitas import config as C
    from civitas.engine import Engine
    sys.path.insert(0, str(ROOT / "scripts"))
    import make_demo_data
    d = tmp_path / "demo_only"; (d / "raw").mkdir(parents=True)
    shutil.copy(ROOT / "data" / "raw" / "delhi_wards.geojson", d / "raw")
    monkeypatch.setattr(C, "DATA_DIR", d)
    make_demo_data.main()
    e = Engine(d)
    assert e.ready and e.synthetic and e.data_quality == "demo_synthetic" and set(e.layers) == {"wards", "grid"}
    gj = e.layer("grid").geojson()
    assert gj["metadata"]["data_quality"] == "demo_synthetic" and "SYNTHETIC" in gj["metadata"]["warning"]
    assert all(f["properties"]["is_synthetic"] is True for f in gj["features"])
    assert "SYNTHETIC" in e.layer("wards").report_markdown()
    assert e.layer("wards").scenario(preset="recommended")["data_quality"] == "demo_synthetic"
    # real data present -> demo ignored, nothing labelled synthetic
    shutil.copytree(data_dir / "processed", d / "processed")
    e2 = Engine(d)
    assert e2.ready and not e2.synthetic and e2.layer("grid").geojson()["metadata"]["data_quality"] == "real"
    assert all(f["properties"]["is_synthetic"] is False for f in e2.layer("wards").geojson()["features"])


def test_demo_api_headers_and_database_flag(tmp_path, monkeypatch):
    import sqlite3
    from fastapi.testclient import TestClient
    from civitas import api, config as C
    from civitas.engine import Engine
    sys.path.insert(0, str(ROOT / "scripts"))
    import make_demo_data, build_database
    d = tmp_path / "demo_api"; (d / "raw").mkdir(parents=True); (d / "processed").mkdir()
    shutil.copy(ROOT / "data" / "raw" / "delhi_wards.geojson", d / "raw")
    monkeypatch.setattr(C, "DATA_DIR", d)
    make_demo_data.main()
    monkeypatch.setattr(api, "_engine", Engine(d))
    c = TestClient(api.app)
    h = c.get("/api/health")
    assert h.json()["data_quality"] == "demo_synthetic" and h.headers["x-civitas-data-quality"] == "demo_synthetic"
    assert c.get("/api/meta").json()["warning"]
    db = build_database.build(d, d / "t.db", "grid")
    con = sqlite3.connect(db)
    assert con.execute("select count(*) from grid_cells where is_synthetic=0").fetchone()[0] == 0


def test_import_wards_esri_json(tmp_path):
    esri = ROOT / "data" / "raw" / "delhi_wards_2022_esri.json"
    if not esri.exists():
        pytest.skip("source Esri JSON not shipped")
    sys.path.insert(0, str(ROOT / "scripts"))
    import import_wards
    out = tmp_path / "w.geojson"
    res = import_wards.convert(str(esri), out)
    assert len(res) == 250 and list(res["Ward_No"].astype(int)) == list(range(1, 251))
    assert 1300 < res.to_crs(32643).area.sum() / 1e6 < 1500
