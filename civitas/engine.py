"""Loads real zone geometry + satellite-derived indices, runs the analysis, serves results."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
from shapely.geometry import mapping

from . import config as C
from . import recommendations, scenario
from .access import access_scores, protected_fraction
from .analysis import classify, fit_reference, summarise
from .zones import area_km2, build_grid, load_wards, wards_fingerprint

PROP_FIELDS = ["zone_id", "name", "area_km2", "pop", "pop_density", "lst_c", "uhi_c", "ndvi", "built_pct", "green_pct", "tree_pct",
               "water_pct", "crop_pct", "elev_m", "slope_deg", "risk_score", "suitability",
               "heat_level", "green_level", "density_level", "drainage_level", "risk_level", "site_level", "site_reason",
               "grid_id", "heat_score", "vegetation_score", "builtup_score", "ventilation_score", "access_score",
               "protected", "protected_source", "climate_vulnerability", "risk_band", "risk_colour_name", "suitability_score"]


class DataNotReady(Exception):
    pass


def _num(v):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return None
    if isinstance(v, (np.floating, float)):
        return round(float(v), 3)
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    return v


class Layer:
    def __init__(self, name, gdf, indices, facilities=None, protected_utm=None, population=None,
                 synthetic=False, access_types=None):
        self.name = name
        self.synthetic = bool(synthetic)
        merged = gdf.merge(indices, on="zone_id", how="inner")
        merged["area_km2"] = area_km2(merged)
        if population is not None:
            merged = merged.merge(population[["zone_id", "pop"]], on="zone_id", how="left")
            merged["pop_density"] = merged["pop"] / merged["area_km2"]
        else:
            merged["pop"] = np.nan
            merged["pop_density"] = np.nan
        core = merged.dropna(subset=C.CORE_COLS)
        self.excluded = sorted(set(merged["zone_id"]) - set(core["zone_id"]))
        core = core.reset_index(drop=True)
        if facilities is not None and len(facilities):
            core["access_score"] = access_scores(core, facilities, access_types).to_numpy()
        else:
            core["access_score"] = np.nan
        if protected_utm is not None:
            core["protected_frac"] = protected_fraction(core, protected_utm).to_numpy()
            core["protected"] = core["protected_frac"] >= C.PROTECTED_MIN_FRAC
            core["protected_source"] = "osm"
        else:      # proxy only - clearly labelled
            core["protected"] = (core["tree_pct"] >= C.TREE_EXCLUDE_PCT) | (core["water_pct"] >= C.WATER_EXCLUDE_PCT)
            core["protected_source"] = "proxy_land_cover"
        self.base = core
        self.ref = fit_reference(self.base)
        self.df = classify(self.base, self.ref)
        self._cache = {}

    def quality_meta(self):
        """Every payload says whether it is real or synthetic demo data."""
        if self.synthetic:
            return {"data_quality": "demo_synthetic", "warning": C.DEMO_WARNING}
        return {"data_quality": "real"}

    # -- geojson ---------------------------------------------------------
    def _geom(self, g):
        return mapping(shapely.set_precision(g, 1e-5))

    def geojson(self, mode="regeneration"):
        key = ("gj", mode)
        if key not in self._cache:
            feats = []
            for _, r in self.df.iterrows():
                props = {k: _num(r[k]) for k in PROP_FIELDS}
                lvl = r["site_level"] if mode == "new_city" else r["risk_level"]
                props["level"], props["colour"] = lvl, C.COLOURS[lvl]
                props["is_synthetic"] = self.synthetic
                feats.append({"type": "Feature", "id": r["zone_id"], "properties": props,
                              "geometry": self._geom(r["geometry"])})
            b = self.df.total_bounds
            self._cache[key] = {"type": "FeatureCollection", "bbox": [round(float(x), 5) for x in b],
                                "metadata": {"layer": self.name, "mode": mode, "n": len(feats), "disclaimer": C.DISCLAIMER,
                                             **self.quality_meta()},
                                "features": feats}
        return self._cache[key]

    def zone(self, zone_id):
        m = self.df[self.df["zone_id"] == zone_id]
        if m.empty:
            return None
        r = m.iloc[0]
        props = {k: _num(r[k]) for k in PROP_FIELDS}
        props.update({k: _num(r[k]) for k in ["shrub_pct", "grass_pct", "bare_pct", "ndbi", "n_obs"] if k in r})
        props["is_synthetic"] = self.synthetic
        return {**self.quality_meta(), "zone": props, "recommendations": recommendations.for_zone(r),
                "geometry": self._geom(r["geometry"])}

    def recommendations(self, level=None, parameter=None, limit=50):
        rows = []
        for _, r in self.df.iterrows():
            for rec in recommendations.for_zone(r):
                if level and rec["level"] != level:
                    continue
                if parameter and rec["parameter"] != parameter:
                    continue
                rows.append({"zone_id": r["zone_id"], "zone_name": r["name"], "risk_score": _num(r["risk_score"]), **rec})
        rows.sort(key=lambda x: (x["priority"], -(x["risk_score"] or 0)))
        return rows[:limit]

    def summary(self):
        s = summarise(self.df)
        worst = self.df.sort_values("risk_score", ascending=False).head(10)
        best = self.df[self.df["site_level"] == "opportunity"].sort_values("suitability", ascending=False).head(10)
        s["top_risk_zones"] = [{"zone_id": r["zone_id"], "name": r["name"], "risk_score": _num(r["risk_score"]),
                                "lst_c": _num(r["lst_c"]), "green_pct": _num(r["green_pct"])} for _, r in worst.iterrows()]
        s["top_opportunity_zones"] = [{"zone_id": r["zone_id"], "name": r["name"], "suitability": _num(r["suitability"]),
                                       "built_pct": _num(r["built_pct"]), "area_km2": _num(r["area_km2"])} for _, r in best.iterrows()]
        s["thresholds"] = {"lst_c_moderate_high_critical": [round(x, 2) for x in self.ref["lst_thr"]],
                           "elevation_m_moderate_high_critical": [round(x, 1) for x in self.ref["elev_thr"]],
                           "risk_score_moderate_high_critical": [round(x, 1) for x in self.ref["risk_thr"]],
                           "opportunity_suitability_min": round(self.ref["opp_thr"], 1),
                           "baseline_lst_c": round(self.ref["lst_baseline_c"], 2)}
        s["excluded_zones_no_valid_data"] = self.excluded
        s.update(self.quality_meta())
        return s

    # -- scenarios -------------------------------------------------------
    def scenario(self, preset=None, changes=None, global_green_increase_pp=0.0,
                 global_density_reduction_pct=0.0, target_levels=None):
        ch = {}
        if preset == "recommended":
            ch = scenario.recommended_changes(self.df)
        if global_green_increase_pp or global_density_reduction_pct:
            targets = self.df if not target_levels else self.df[self.df["heat_level"].isin(target_levels)]
            for z in targets["zone_id"]:
                ch[z] = {"green_increase_pp": global_green_increase_pp, "density_reduction_pct": global_density_reduction_pct}
        for z, v in (changes or {}).items():
            ch[z] = v
        if not ch:
            raise ValueError("No changes supplied: give preset='recommended', global_* values, or changes.")
        res = scenario.run(self.base, self.ref, ch)
        after = res["after"]
        zones_after = {r["zone_id"]: {**{k: _num(r[k]) for k in PROP_FIELDS if k not in ("zone_id", "name")},
                                      "level": r["risk_level"], "colour": C.COLOURS[r["risk_level"]]}
                       for _, r in after.iterrows()}
        return {"n_changed_zones": len(res["changed_zones"]), "changed_zones": res["changed_zones"],
                "summary_before": res["summary_before"], "summary_after": res["summary_after"],
                "zones_after": zones_after, "temperature_model": res["model"], "warnings": res["warnings"],
                "note": "Temperature change uses a statistical fit on Delhi's own zones (not a physics simulation).",
                "disclaimer": C.DISCLAIMER, **self.quality_meta()}

    def report_markdown(self):
        s = self.summary()
        L = [f"# CIVITAS - Delhi urban intelligence report ({self.name} layer)", ""]
        if self.synthetic:
            L += [f"> **{C.DEMO_WARNING}**", ""]
        L += [f"*{C.DISCLAIMER}*", "",
             "## City snapshot", f"- Zones analysed: {s['n_zones']} covering {s['area_km2']} km²",
             f"- Area-weighted mean land-surface temperature (pre-monsoon): {s['mean_lst_c']} °C "
             f"({s['mean_uhi_c']:+} °C vs least-built-up zones)",
             f"- Mean green cover: {s['mean_green_pct']}%  |  mean built-up: {s['mean_built_pct']}%", "",
             "## Overall risk by zone count"]
        for k, v in sorted(s["counts"]["risk_level"].items()):
            L.append(f"- {k}: {v} zones ({s['area_by_level_km2']['risk_level'].get(k, 0)} km²)")
        L += ["", "## Ten highest-risk zones", "| Zone | Risk | LST °C | Green % |", "|---|---|---|---|"]
        for z in s["top_risk_zones"]:
            L.append(f"| {z['name']} ({z['zone_id']}) | {z['risk_score']} | {z['lst_c']} | {z['green_pct']} |")
        L += ["", "## Top development opportunities", "| Zone | Suitability | Built-up % | Area km² |", "|---|---|---|---|"]
        for z in s["top_opportunity_zones"]:
            L.append(f"| {z['name']} ({z['zone_id']}) | {z['suitability']} | {z['built_pct']} | {z['area_km2']} |")
        L += ["", "## Priority recommendations"]
        for r in self.recommendations(limit=15):
            L.append(f"- **{r['zone_name']}** [{r['parameter']}/{r['level']}]: {r['recommendation']} _{r['evidence']}_")
        return "\n".join(L)


class Engine:
    """Real data (data/processed) always wins. If there is none, the clearly-labelled synthetic demo set
    (data/demo, made by scripts/make_demo_data.py) is used so Members 2/3 are never blocked."""

    def __init__(self, data_dir: Path = C.DATA_DIR):
        self.data_dir = Path(data_dir)
        self.layers: dict[str, Layer] = {}
        self.meta: dict = {}
        self.problem: str | None = None
        self.facilities = None
        self.osm_coverage: dict = {}
        self.synthetic = False
        self.stats_dir: Path | None = None
        self._load()

    @property
    def data_quality(self):
        return "demo_synthetic" if self.synthetic else "real"

    @property
    def warning(self):
        return C.DEMO_WARNING if self.synthetic else None

    def _load(self):
        raw = self.data_dir / "raw" / "delhi_wards.geojson"
        proc, demo = self.data_dir / "processed", self.data_dir / "demo"
        if not raw.exists():
            self.problem = f"Missing {raw}"
            return
        wards = load_wards(raw)
        if (proc / "wards_indices.csv").exists():
            src = proc
        elif (demo / "wards_indices.csv").exists():
            src, self.synthetic = demo, True
        else:
            self.problem = ("Satellite indices not generated yet. Run:  python scripts/fetch_satellite.py  "
                            "(needs internet; see README) - or  python scripts/make_demo_data.py  for the labelled synthetic demo set.")
            return
        self.stats_dir = src
        if (src / "meta.json").exists():
            self.meta = json.loads((src / "meta.json").read_text())
        w_csv, g_csv = src / "wards_indices.csv", src / "grid_indices.csv"
        wi = pd.read_csv(w_csv)
        self._check(wi, w_csv)
        if not self._same_ward_map(wards, wi, w_csv):
            return
        pw, pg_ = src / "population_wards.csv", src / "population_grid.csv"
        prot, access_types = None, None
        if not self.synthetic:            # facilities / protected land are real OSM data - never mixed into the demo set
            if (proc / "facilities.csv").exists():
                self.facilities = pd.read_csv(proc / "facilities.csv")
            if (proc / "osm_coverage.json").exists():
                self.osm_coverage = json.loads((proc / "osm_coverage.json").read_text())
                access_types = [t for t in C.ACCESS_TYPES if t in self.osm_coverage.get("complete_types", [])]
            if (proc / "protected_areas.geojson").exists():
                import geopandas as gpd
                pg = gpd.read_file(proc / "protected_areas.geojson")
                if len(pg):
                    prot = pg.to_crs(C.CRS_UTM).geometry.union_all()
        self.layers["wards"] = Layer("wards", wards, wi, self.facilities, prot,
                                     pd.read_csv(pw) if pw.exists() else None, self.synthetic, access_types)
        if g_csv.exists():
            gi = pd.read_csv(g_csv)
            self._check(gi, g_csv, extra=["ix", "iy"])
            grid = build_grid(gi[["zone_id", "ix", "iy"]], wards)
            self.layers["grid"] = Layer("grid", grid, gi.drop(columns=["ix", "iy"]), self.facilities, prot,
                                        pd.read_csv(pg_) if pg_.exists() else None, self.synthetic, access_types)

    def _same_ward_map(self, wards, wi, path) -> bool:
        """Refuse statistics that were computed for another ward list (e.g. the old 290-ward file) instead of
        silently attaching them to the wrong wards."""
        ids_ok = set(wi["zone_id"]) == set(wards["zone_id"])
        sha = self.meta.get("wards_sha1")
        sha_ok = sha is None or sha == wards_fingerprint(wards)
        if ids_ok and sha_ok:
            return True
        self.problem = (f"{path.parent.name}/{path.name} was computed for a different ward map ({len(wi)} rows) than "
                        f"data/raw/delhi_wards.geojson ({len(wards)} wards). Re-run:  python scripts/fetch_satellite.py "
                        f"(rasters are cached in .cache/, so it only takes seconds) and, for the demo set, python scripts/make_demo_data.py")
        return False

    @staticmethod
    def _check(df, path, extra=()):
        missing = [c for c in C.INDEX_COLS + list(extra) if c not in df.columns]
        if missing:
            raise ValueError(f"{path.name} is missing columns: {missing}")

    @property
    def ready(self):
        return self.problem is None and "wards" in self.layers

    def layer(self, name):
        if not self.ready:
            raise DataNotReady(self.problem or "No data loaded")
        if name not in self.layers:
            raise KeyError(name)
        return self.layers[name]
