"""All tunable numbers live here. Thresholds are PLANNING ASSUMPTIONS, not statutory
standards - change them freely and re-run; nothing else needs editing."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("CIVITAS_DATA_DIR", ROOT / "data"))

CRS_GEO = "EPSG:4326"
CRS_UTM = "EPSG:32643"          # UTM 43N - covers Delhi, metres
GRID_CELL_M = 1000              # analysis grid cell size
GRID_MIN_COVER = 0.4            # keep border cells with >=40% of pixels inside Delhi

# --- satellite / fetch settings ---------------------------------------------
LANDSAT_RES_M = 30
WORLDCOVER_RES_M = 10
HOT_SEASON = ("04-01", "06-15")  # pre-monsoon, peak surface heat in Delhi
DEFAULT_YEARS = (2024, 2025, 2026)
MAX_CLOUD = 30
MIN_VALID_OBS = 3                # per-pixel clear observations needed for LST

# --- risk model --------------------------------------------------------------
# exposure (population density) is used only when population data is present; weights are then renormalised
RISK_WEIGHTS = {"heat": 0.30, "green": 0.25, "density": 0.15, "drainage": 0.10, "exposure": 0.20}
GREEN_TARGET_PCT = 20.0          # green (tree+shrub+grass) share used for recommendations
GREEN_FULL_SCORE_PCT = 30.0      # >= this share => zero green stress
DENSITY_HIGH_PCT = (50.0, 70.0, 85.0)   # built-up % -> moderate / high / critical
GREEN_LOW_PCT = (20.0, 10.0, 5.0)       # green %    -> moderate / high / critical
HEAT_QUANTILES = (0.50, 0.75, 0.90)     # relative to Delhi: moderate / high / critical
DRAIN_QUANTILES = (0.30, 0.15, 0.05)    # lowest elevations in Delhi
RISK_QUANTILES = (0.50, 0.75, 0.90)

# --- new-city suitability ----------------------------------------------------
# no heat term: in Delhi's dry season fallow/crop land is the hottest land, so "coolness" would wrongly penalise greenfield sites
SUIT_WEIGHTS = {"vacancy": 0.35, "flat": 0.15, "elevation": 0.25, "cool": 0.0, "no_trees": 0.25}
SLOPE_FULL_PENALTY_DEG = 5.0
TREE_EXCLUDE_PCT = 40.0          # proxy for forest / Ridge-like land - do not clear
WATER_EXCLUDE_PCT = 20.0
ALREADY_BUILT_PCT = 60.0         # not "vacant" -> use Regeneration mode
OPPORTUNITY_QUANTILE = 0.70      # top 30% of eligible zones are "opportunity"

# --- scenario defaults ("recommended package") ------------------------------
PRESET_GREEN_PP = {"critical": 10.0, "high": 5.0}   # percentage points added to flagged zones
PRESET_DENSITY_REDUCTION_PCT = 10.0                 # for critical-density zones

COLOURS = {
    "critical": "#D32F2F",
    "high": "#F57C00",
    "moderate": "#FBC02D",
    "suitable": "#388E3C",
    "opportunity": "#1976D2",
}
LEGEND = [
    {"level": "critical", "colour": COLOURS["critical"], "label": "Critical risk", "meaning": "Immediate attention"},
    {"level": "high", "colour": COLOURS["high"], "label": "High risk", "meaning": "Needs intervention"},
    {"level": "moderate", "colour": COLOURS["moderate"], "label": "Moderate risk", "meaning": "Requires monitoring"},
    {"level": "suitable", "colour": COLOURS["suitable"], "label": "Suitable", "meaning": "Within selected criteria"},
    {"level": "opportunity", "colour": COLOURS["opportunity"], "label": "Opportunity", "meaning": "Potential development area"},
]

INDEX_COLS = ["zone_id", "lst_c", "ndvi", "ndbi", "n_obs", "built_pct", "tree_pct", "shrub_pct",
              "grass_pct", "crop_pct", "bare_pct", "water_pct", "elev_m", "slope_deg"]
CORE_COLS = ["lst_c", "built_pct", "tree_pct", "shrub_pct", "grass_pct", "crop_pct", "water_pct", "elev_m", "slope_deg"]

DISCLAIMER = ("CIVITAS is a decision-support tool. Outputs are screening-level indicators derived from "
              "satellite data and are not approved plans; they must be reviewed by qualified planners.")

# --- contract with Members 2/3 (from the team database package) --------------
BAND = {"suitable": "Low", "moderate": "Moderate", "high": "High", "critical": "Critical"}
BAND_COLOUR = {"Low": "green", "Moderate": "yellow", "High": "orange", "Critical": "red"}
FACILITY_TYPES = ["hospital", "school", "fire_station", "police_station", "park", "public_transport_hub"]
ACCESS_TYPES = ["hospital", "school", "park", "public_transport_hub"]   # used for access_score
PROTECTED_MIN_FRAC = 0.5         # zone is 'protected' if >=50% of its area overlaps protected polygons

DEMO_WARNING = ("SYNTHETIC DEMO DATA - these numbers are NOT satellite measurements. They exist only so the UI and API "
                "can be built and tested offline; never present them as results.")

POP_EXCLUDE_QUANTILE = 0.60     # new-city: zones above this population-density percentile are not "vacant"
