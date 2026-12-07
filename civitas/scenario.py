"""Scenario engine: 'what if we add green / reduce density?'

The temperature response is NOT a physics simulation. It is an ordinary-least-squares fit,
on Delhi's own zones, of land-surface temperature against built-up % and green %:
    LST ~ b0 + b_built * built% + b_green * green% + b_crop * crop%
A scenario changes the zone's built/green shares and applies the fitted coefficients to the
*change* only (zone-specific residuals stay). Treat results as indicative, not predictive."""
import numpy as np
import pandas as pd

from . import config as C
from .analysis import add_derived, classify, summarise


def fit_lst_model(df: pd.DataFrame) -> dict:
    """LST ~ b0 + b_built*built% + b_green*green% + b_crop*crop%.  Cropland is its own term because in Delhi's
    dry pre-monsoon season harvested/fallow fields are the hottest land. Converting built-up to green changes
    LST by (b_green - b_built) per percentage point, which does not depend on the omitted baseline."""
    X = np.column_stack([np.ones(len(df)), df["built_pct"], df["green_pct"], df["crop_pct"]])
    y = df["lst_c"].to_numpy()
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    ss_res, ss_tot = float((resid ** 2).sum()), float(((y - y.mean()) ** 2).sum())
    n, k = X.shape
    sigma2 = ss_res / max(n - k, 1)
    cov = sigma2 * np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.diag(cov))
    diff = float(beta[2] - beta[1])
    se_diff = float(np.sqrt(max(cov[1, 1] + cov[2, 2] - 2 * cov[1, 2], 0)))
    warns = []
    if diff >= 0:
        warns.append("In this data greening is not cooler than built-up, so scenario cooling is unreliable.")
    elif abs(diff) < 2 * se_diff:
        warns.append("The cooling effect of greening vs built-up is not statistically distinguishable from zero here.")
    return {"intercept": float(beta[0]), "b_built": float(beta[1]), "b_green": float(beta[2]), "b_crop": float(beta[3]),
            "se_built": float(se[1]), "se_green": float(se[2]),
            "cooling_per_pp_green_replacing_built_c": diff, "se_cooling": se_diff,
            "r2": 1 - ss_res / ss_tot if ss_tot else 0.0, "n": int(n),
            "built_range": [float(df["built_pct"].min()), float(df["built_pct"].max())],
            "green_range": [float(df["green_pct"].min()), float(df["green_pct"].max())],
            "warnings": warns}


def recommended_changes(d: pd.DataFrame) -> dict:
    """The default CIVITAS package: green up hot zones, thin out the densest zones."""
    ch = {}
    for _, r in d.iterrows():
        gpp = C.PRESET_GREEN_PP.get(r["heat_level"], 0.0)
        dred = C.PRESET_DENSITY_REDUCTION_PCT if r["density_level"] == "critical" else 0.0
        if gpp or dred:
            ch[r["zone_id"]] = {"green_increase_pp": gpp, "density_reduction_pct": dred}
    return ch


def apply_changes(base: pd.DataFrame, changes: dict) -> pd.DataFrame:
    """changes: {zone_id: {green_increase_pp, density_reduction_pct}}.
    green_increase_pp   - percentage points of zone area turned from built-up to green.
    density_reduction_pct - relative % cut in built-up area; reclaimed land becomes green."""
    d = base.copy().set_index("zone_id")
    for zid, ch in changes.items():
        if zid not in d.index:
            continue
        built, green = d.at[zid, "built_pct"], d.at[zid, "green_pct"]
        gpp = max(0.0, float(ch.get("green_increase_pp", 0.0)))
        dred = min(max(0.0, float(ch.get("density_reduction_pct", 0.0))), 100.0)
        take = min(gpp, built)                       # greening replaces built/paved area first
        built2, green2 = built - take, green + take
        freed = built2 * dred / 100.0
        built2, green2 = built2 - freed, green2 + freed
        green2 = min(green2, 100.0)
        d.at[zid, "built_pct"] = built2
        d.at[zid, "green_pct"] = green2
        # green_pct is re-derived as tree+shrub+grass elsewhere, so ALL new green must be booked in those classes:
        # half becomes tree canopy, half grass/open green (assumption). Booking only the canopy half under-counted it.
        added = green2 - green
        d.at[zid, "tree_pct"] = d.at[zid, "tree_pct"] + added * 0.5
        d.at[zid, "grass_pct"] = d.at[zid, "grass_pct"] + added * 0.5
    return d.reset_index()


def run(base: pd.DataFrame, ref: dict, changes: dict) -> dict:
    base = add_derived(base)
    model = fit_lst_model(base)
    after = apply_changes(base, changes)
    after["lst_c"] = (base["lst_c"].to_numpy()
                      + model["b_built"] * (after["built_pct"].to_numpy() - base["built_pct"].to_numpy())
                      + model["b_green"] * (after["green_pct"].to_numpy() - base["green_pct"].to_numpy()))
    before_c, after_c = classify(base, ref), classify(after, ref)
    warns = list(model["warnings"])
    out_of_range = [z for z, a in zip(after_c["zone_id"], after_c["green_pct"])
                    if a > model["green_range"][1] + 1e-9]
    if out_of_range:
        warns.append(f"{len(out_of_range)} zone(s) end above the green share seen anywhere in Delhi today; cooling there is extrapolated.")
    rows = []
    b = before_c.set_index("zone_id")
    for _, a in after_c.iterrows():
        z = a["zone_id"]
        if z not in changes:
            continue
        rows.append({"zone_id": z, "name": a["name"],
                     "lst_before_c": round(float(b.at[z, "lst_c"]), 2), "lst_after_c": round(float(a["lst_c"]), 2),
                     "delta_lst_c": round(float(a["lst_c"] - b.at[z, "lst_c"]), 2),
                     "green_before_pct": round(float(b.at[z, "green_pct"]), 2), "green_after_pct": round(float(a["green_pct"]), 2),
                     "built_before_pct": round(float(b.at[z, "built_pct"]), 2), "built_after_pct": round(float(a["built_pct"]), 2),
                     "risk_before": round(float(b.at[z, "risk_score"]), 1), "risk_after": round(float(a["risk_score"]), 1),
                     "risk_level_before": b.at[z, "risk_level"], "risk_level_after": a["risk_level"]})
    return {"before": before_c, "after": after_c, "changed_zones": rows, "model": model, "warnings": warns,
            "summary_before": summarise(before_c), "summary_after": summarise(after_c)}
