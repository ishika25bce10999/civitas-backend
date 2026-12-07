"""Rule-based recommendations. Every sentence quotes the zone's own measured values."""
from . import config as C

PRIORITY = {"critical": 1, "high": 2, "moderate": 3}


def for_zone(r) -> list[dict]:
    recs = []

    def add(parameter, level, concern, action, evidence):
        recs.append({"parameter": parameter, "level": level, "priority": PRIORITY.get(level, 4),
                     "concern": concern, "recommendation": action, "evidence": evidence})

    if r["heat_level"] in ("critical", "high"):
        add("heat", r["heat_level"], "High surface heat exposure",
            "Increase street-tree canopy and shaded public space; use cool/reflective roofs and "
            "lighter paving on large flat surfaces.",
            f"Mean pre-monsoon land-surface temperature {r['lst_c']:.1f} °C, "
            f"{r['uhi_c']:+.1f} °C versus Delhi's least-built-up zones.")
    if r["green_level"] in ("critical", "high", "moderate"):
        gap = max(0.0, C.GREEN_TARGET_PCT - r["green_pct"])
        add("green", r["green_level"], "Low green cover",
            f"Introduce pocket parks and a connected green corridor; about {gap:.0f} percentage points "
            f"more green is needed to reach the {C.GREEN_TARGET_PCT:.0f}% planning target (adjustable).",
            f"Green cover (trees+shrub+grass) is {r['green_pct']:.1f}% of the zone.")
    if r["density_level"] in ("critical", "high"):
        add("density", r["density_level"], "Very dense built-up fabric",
            "Reconsider building density: avoid further infill, protect remaining open space and "
            "plan redevelopment with setbacks and open-space buffers.",
            f"Built-up area is {r['built_pct']:.1f}% of the zone.")
    if r["drainage_level"] in ("critical", "high"):
        add("drainage", r["drainage_level"], "Low-lying ground (drainage / flood exposure)",
            "Avoid new construction here; add retention areas and permeable surfaces and check "
            "official flood-hazard maps before any development.",
            f"Mean elevation {r['elev_m']:.0f} m, among the lowest in Delhi (DEM-based proxy).")
    if r["site_level"] == "opportunity":
        add("opportunity", "opportunity", "Development opportunity",
            "Candidate for mixed-use or residential development, subject to Master Plan land-use, "
            "ownership and environmental clearances (not in this dataset).",
            f"{r['site_reason']}. Suitability {r['suitability']:.0f}/100; built-up {r['built_pct']:.0f}%, "
            f"green {r['green_pct']:.0f}%, slope {r['slope_deg']:.1f}°.")
    recs.sort(key=lambda x: x["priority"])
    return recs
