"""FastAPI service. Run:  uvicorn civitas.api:app --reload --port 8000   (docs at /docs)"""
from contextlib import asynccontextmanager
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from . import __version__
from . import config as C
from .engine import DataNotReady, Engine

_engine: Optional[Engine] = None


@asynccontextmanager
async def lifespan(_app):
    e = engine()
    bar = "=" * 78
    if e.ready and e.synthetic:
        print(f"\n{bar}\n  DEMO DATA - SYNTHETIC. {C.DEMO_WARNING}\n  Real data: python scripts/fetch_all.py\n{bar}\n", flush=True)
    elif e.ready:
        print(f"\nCIVITAS API: REAL data loaded ({len(e.layers.get('wards').df)} wards).\n", flush=True)
    else:
        print(f"\nCIVITAS API: no data ready - {e.problem}\n", flush=True)
    yield


app = FastAPI(title="CIVITAS Urban Intelligence API (Delhi)", version=__version__, description=C.DISCLAIMER, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
                   expose_headers=["X-Civitas-Data-Quality"])


@app.middleware("http")
async def quality_header(request: Request, call_next):
    resp = await call_next(request)
    e = _engine
    resp.headers["X-Civitas-Data-Quality"] = e.data_quality if (e is not None and e.ready) else "none"
    return resp


def engine() -> Engine:
    global _engine
    if _engine is None or not _engine.ready:
        _engine = Engine()
    return _engine


def get_layer(layer: str):
    try:
        return engine().layer(layer)
    except DataNotReady as e:
        raise HTTPException(503, str(e))
    except KeyError:
        raise HTTPException(404, f"Unknown layer '{layer}'. Available: {list(engine().layers)}")


Layer_ = Literal["wards", "grid"]
Mode_ = Literal["regeneration", "new_city"]


@app.get("/api/health")
def health():
    e = engine()
    return {"status": "ok" if e.ready else "data_not_ready", "detail": e.problem, "version": __version__,
            "layers": list(e.layers), "data_quality": e.data_quality if e.ready else None,
            "warning": e.warning if e.ready else None}


@app.get("/api/meta")
def meta():
    e = engine()
    return {"city": "Delhi", "legend": C.LEGEND, "risk_weights": C.RISK_WEIGHTS, "suitability_weights": C.SUIT_WEIGHTS,
            "assumptions": {"green_target_pct": C.GREEN_TARGET_PCT, "tree_exclude_pct": C.TREE_EXCLUDE_PCT,
                            "already_built_pct": C.ALREADY_BUILT_PCT},
            "data_sources": e.meta.get("sources", []), "data_generated_at": e.meta.get("generated_at"),
            "landsat_scenes_used": e.meta.get("landsat_scene_count"), "disclaimer": C.DISCLAIMER,
            "ready": e.ready, "problem": e.problem,
            "data_quality": e.data_quality if e.ready else None, "warning": e.warning if e.ready else None,
            "n_wards": e.meta.get("n_wards"), "osm_coverage": e.osm_coverage or None}


@app.get("/api/zones")
def zones(layer: Layer_ = "wards", mode: Mode_ = "regeneration"):
    """GeoJSON FeatureCollection. properties.level/colour follow `mode`: risk for regeneration, site class for new_city."""
    return get_layer(layer).geojson(mode)


@app.get("/api/zones/{layer}/{zone_id}")
def zone_detail(layer: Layer_, zone_id: str):
    z = get_layer(layer).zone(zone_id)
    if z is None:
        raise HTTPException(404, f"Zone {zone_id} not found")
    return z


@app.get("/api/recommendations")
def recs(layer: Layer_ = "wards", level: Optional[str] = None, parameter: Optional[str] = None,
         limit: int = Query(50, ge=1, le=500)):
    return {"layer": layer, "items": get_layer(layer).recommendations(level, parameter, limit)}


@app.get("/api/summary")
def summary(layer: Layer_ = "wards"):
    return get_layer(layer).summary()


class ZoneChange(BaseModel):
    green_increase_pp: float = Field(0, ge=0, le=100, description="percentage points of zone area turned from built-up to green")
    density_reduction_pct: float = Field(0, ge=0, le=100, description="relative % cut in built-up area")


class ScenarioRequest(BaseModel):
    layer: Layer_ = "wards"
    preset: Optional[Literal["recommended"]] = None
    global_green_increase_pp: float = Field(0, ge=0, le=100)
    global_density_reduction_pct: float = Field(0, ge=0, le=100)
    target_heat_levels: Optional[list[Literal["moderate", "high", "critical"]]] = Field(
        None, description="restrict the global_* change to zones at these heat levels")
    changes: Optional[dict[str, ZoneChange]] = None


@app.post("/api/scenario")
def run_scenario(req: ScenarioRequest):
    lyr = get_layer(req.layer)
    try:
        return lyr.scenario(req.preset, {k: v.model_dump() for k, v in (req.changes or {}).items()},
                            req.global_green_increase_pp, req.global_density_reduction_pct, req.target_heat_levels)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/api/report", response_class=PlainTextResponse)
def report(layer: Layer_ = "wards"):
    return get_layer(layer).report_markdown()


@app.get("/api/facilities")
def facilities(facility_type: Optional[str] = None):
    """Real facility points (OpenStreetMap) - empty list until scripts/fetch_osm.py has been run."""
    e = engine()
    if not e.ready:
        raise HTTPException(503, e.problem)
    f = e.facilities
    if f is None:
        return {"items": [], "facilities": [], "note": "Run scripts/fetch_osm.py to load real facilities."}
    if facility_type:
        f = f[f["facility_type"] == facility_type]
    rows = f.where(f.notna(), None).to_dict("records")
    return {"items": rows, "facilities": rows, "coverage": e.osm_coverage or None}
