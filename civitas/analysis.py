"""Risk + suitability classification. Thresholds are fitted once on the baseline data
(`fit_reference`) and then re-used for scenarios, so before/after are comparable."""
import numpy as np
import pandas as pd

from . import config as C

LEVEL_ORDER = ["suitable", "moderate", "high", "critical"]


def _ecdf(ref_sorted: np.ndarray, x):
    x = np.asarray(x, dtype="float64")
    return np.searchsorted(ref_sorted, x, side="right") / len(ref_sorted)


def add_derived(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["green_pct"] = (df["tree_pct"] + df["shrub_pct"] + df["grass_pct"]).clip(0, 100)
    return df


def fit_reference(df: pd.DataFrame) -> dict:
    """Quantile thresholds + ECDF reference arrays from the baseline zones."""
    df = add_derived(df)
    lst = np.sort(df["lst_c"].to_numpy())
    elev = np.sort(df["elev_m"].to_numpy())
    has_pop = "pop_density" in df and df["pop_density"].notna().all()
    low_built = df["built_pct"] <= df["built_pct"].quantile(0.25)
    ref = {
        "lst_sorted": lst,
        "elev_sorted": elev,
        "ndvi_sorted": np.sort(df["ndvi"].dropna().to_numpy()),
        "lst_baseline_c": float(df.loc[low_built, "lst_c"].median()),
        "has_pop": bool(has_pop),
        "popd_sorted": np.sort(df["pop_density"].to_numpy()) if has_pop else None,
        "popd_excl": float(df["pop_density"].quantile(C.POP_EXCLUDE_QUANTILE)) if has_pop else None,
        "lst_thr": [float(np.quantile(lst, q)) for q in C.HEAT_QUANTILES],      # mod/high/crit
        "elev_thr": [float(np.quantile(elev, q)) for q in C.DRAIN_QUANTILES],   # mod/high/crit
    }
    scored = _score(df, ref)
    ref["risk_thr"] = [float(np.quantile(scored["risk_score"], q)) for q in C.RISK_QUANTILES]
    elig = _eligible(scored, ref)
    ref["opp_thr"] = float(np.quantile(scored.loc[elig, "suitability"], C.OPPORTUNITY_QUANTILE)) if elig.any() else 100.0
    ref["suit_median"] = float(scored.loc[elig, "suitability"].median()) if elig.any() else 0.0
    return ref


def _level_up(value, thresholds):
    """value >= thresholds[i] -> index; returns 0..3 (suitable..critical). thresholds ascending severity."""
    return int(sum(value >= t for t in thresholds))


def _level_down(value, thresholds):
    """lower value = worse; thresholds are descending severity cut-offs (value <= t)."""
    return int(sum(value <= t for t in thresholds))


def _score(df: pd.DataFrame, ref: dict) -> pd.DataFrame:
    d = df.copy()
    w = dict(C.RISK_WEIGHTS)
    if not ref.get("has_pop"):
        w.pop("exposure", None)
    tot = sum(w.values())
    w = {k: v / tot for k, v in w.items()}
    heat_s = _ecdf(ref["lst_sorted"], d["lst_c"])
    green_s = 1 - np.minimum(d["green_pct"] / C.GREEN_FULL_SCORE_PCT, 1)
    dens_s = np.minimum(d["built_pct"] / 100.0, 1)
    drain_s = 1 - _ecdf(ref["elev_sorted"], d["elev_m"])
    risk = w["heat"] * heat_s + w["green"] * green_s + w["density"] * dens_s + w["drainage"] * drain_s
    if "exposure" in w:
        risk = risk + w["exposure"] * _ecdf(ref["popd_sorted"], d["pop_density"])
    d["risk_score"] = 100 * risk
    s = C.SUIT_WEIGHTS
    d["suitability"] = 100 * (
        s["vacancy"] * (1 - d["built_pct"] / 100.0)
        + s["flat"] * (1 - np.minimum(d["slope_deg"] / C.SLOPE_FULL_PENALTY_DEG, 1))
        + s["elevation"] * _ecdf(ref["elev_sorted"], d["elev_m"])
        + s["cool"] * (1 - heat_s)
        + s["no_trees"] * (1 - np.minimum(d["tree_pct"] / C.TREE_EXCLUDE_PCT, 1))
    )
    return d


def _eligible(d: pd.DataFrame, ref: dict) -> pd.Series:
    low_lying = d["elev_m"] <= ref["elev_thr"][1]
    no = pd.Series(False, index=d.index)
    prot = d["protected"].astype(bool) if "protected" in d else no
    populated = (d["pop_density"] > ref["popd_excl"]) if ref.get("has_pop") else no
    return (~prot) & (~populated) & (d["built_pct"] < C.ALREADY_BUILT_PCT) & (d["tree_pct"] < C.TREE_EXCLUDE_PCT) \
        & (d["water_pct"] < C.WATER_EXCLUDE_PCT) & (~low_lying)


def classify(df: pd.DataFrame, ref: dict) -> pd.DataFrame:
    d = _score(add_derived(df), ref)
    d["uhi_c"] = d["lst_c"] - ref["lst_baseline_c"]
    d["heat_level"] = [LEVEL_ORDER[_level_up(v, ref["lst_thr"])] for v in d["lst_c"]]
    d["green_level"] = [LEVEL_ORDER[_level_down(v, C.GREEN_LOW_PCT)] for v in d["green_pct"]]
    d["density_level"] = [LEVEL_ORDER[_level_up(v, C.DENSITY_HIGH_PCT)] for v in d["built_pct"]]
    d["drainage_level"] = [LEVEL_ORDER[_level_down(v, ref["elev_thr"])] for v in d["elev_m"]]
    d["risk_level"] = [LEVEL_ORDER[_level_up(v, ref["risk_thr"])] for v in d["risk_score"]]

    d["eligible"] = _eligible(d, ref)
    levels, reasons = [], []
    for _, r in d.iterrows():
        if "protected" in d and bool(r["protected"]) and r.get("protected_source") == "osm":
            levels.append("critical"); reasons.append("Overlaps mapped protected/forest/nature-reserve land (OpenStreetMap)")
        elif r["built_pct"] >= C.ALREADY_BUILT_PCT:
            levels.append("high"); reasons.append("Already largely built-up - use Urban Regeneration mode")
        elif ref.get("has_pop") and r["pop_density"] > ref["popd_excl"]:
            levels.append("high"); reasons.append("Densely populated - use Urban Regeneration mode, not new development")
        elif r["tree_pct"] >= C.TREE_EXCLUDE_PCT:
            levels.append("critical"); reasons.append("Dense tree cover (forest/Ridge-like) - do not clear")
        elif r["water_pct"] >= C.WATER_EXCLUDE_PCT:
            levels.append("critical"); reasons.append("Water body / wetland dominates the zone")
        elif not r["eligible"]:
            levels.append("critical"); reasons.append("Low-lying land with high drainage/flood exposure relative to Delhi")
        elif r["suitability"] >= ref["opp_thr"]:
            levels.append("opportunity"); reasons.append("Low built-up, flat, higher ground, cooler than most of Delhi")
        elif r["suitability"] >= ref["suit_median"]:
            levels.append("suitable"); reasons.append("Acceptable on the screening criteria")
        else:
            levels.append("moderate"); reasons.append("Usable but weaker on suitability criteria")
    d["site_level"] = levels
    d["site_reason"] = reasons
    # ---- team-contract columns (grid_id, 0-1 scores, Low/Moderate/High/Critical) ----
    d["grid_id"] = d["zone_id"]
    d["heat_score"] = _ecdf(ref["lst_sorted"], d["lst_c"])
    d["vegetation_score"] = _ecdf(ref["ndvi_sorted"], d["ndvi"])
    d["builtup_score"] = (d["built_pct"] / 100.0).clip(0, 1)
    d["ventilation_score"] = np.nan          # no real source wired in - deliberately empty
    d["climate_vulnerability"] = d["risk_score"].round().astype(int)
    d["risk_band"] = d["risk_level"].map(C.BAND)
    d["risk_colour_name"] = d["risk_band"].map(C.BAND_COLOUR)
    d["suitability_score"] = d["suitability"] / 100.0
    for col, default in (("access_score", np.nan), ("protected", False), ("protected_source", "none")):
        if col not in d:
            d[col] = default
    return d


def summarise(d: pd.DataFrame, area_col="area_km2") -> dict:
    w = d[area_col]
    out = {
        "n_zones": int(len(d)),
        "area_km2": round(float(w.sum()), 2),
        "mean_lst_c": round(float(np.average(d["lst_c"], weights=w)), 2),
        "mean_uhi_c": round(float(np.average(d["uhi_c"], weights=w)), 2),
        "mean_green_pct": round(float(np.average(d["green_pct"], weights=w)), 2),
        "mean_built_pct": round(float(np.average(d["built_pct"], weights=w)), 2),
        "mean_risk_score": round(float(np.average(d["risk_score"], weights=w)), 2),
        "counts": {}, "area_by_level_km2": {},
    }
    if "pop" in d and d["pop"].notna().all():
        tot = float(d["pop"].sum())
        out["population"] = {"total": int(round(tot)), "mean_density_per_km2": int(round(tot / float(w.sum())))}
        out["population_by_level"] = {}
        for col in ["heat_level", "risk_level"]:
            out["population_by_level"][col] = {k: int(round(v)) for k, v in d.groupby(col)["pop"].sum().items()}
        hi = d.loc[d["heat_level"].isin(["high", "critical"]), "pop"].sum()
        out["population"]["in_high_or_critical_heat"] = int(round(hi))
        out["population"]["share_in_high_or_critical_heat_pct"] = round(100 * float(hi) / tot, 1) if tot else None
    for col in ["heat_level", "green_level", "density_level", "drainage_level", "risk_level", "site_level"]:
        out["counts"][col] = {k: int(v) for k, v in d[col].value_counts().items()}
        out["area_by_level_km2"][col] = {k: round(float(v), 2) for k, v in d.groupby(col)[area_col].sum().items()}
    return out
