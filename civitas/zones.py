"""Zone geometry: Delhi wards (real boundaries) and a 1 km analysis grid."""
import hashlib
from pathlib import Path

import geopandas as gpd
import shapely
from shapely.geometry import box

from .config import CRS_GEO, CRS_UTM, GRID_CELL_M


def load_wards(path: Path) -> gpd.GeoDataFrame:
    """Real MCD ward polygons. zone_id is deterministic (file order) so the fetch script
    and the API always agree."""
    g = gpd.read_file(path).to_crs(CRS_GEO).reset_index(drop=True)
    g["zone_id"] = [f"W{i + 1:03d}" for i in range(len(g))]
    g["name"] = g["Ward_Name"].astype(str).str.title()
    g["ward_no"] = g["Ward_No"].astype(object).where(g["Ward_No"].notna(), None)
    g["geometry"] = shapely.make_valid(g.geometry.values)
    return g[["zone_id", "name", "ward_no", "geometry"]]


def wards_fingerprint(wards: gpd.GeoDataFrame) -> str:
    """Short hash of the ward list (zone id, name, ward number, in order) - deliberately NOT of coordinates or file bytes, so
    Git line-endings and GIS-library rounding differences between machines can never trigger it. Stored next to the satellite
    statistics so the API can refuse numbers computed for a different ward map: zone ids are positional, so a silent mismatch
    would put data on the wrong ward."""
    parts = [f"{z}|{n}|{w}" for z, n, w in zip(wards["zone_id"], wards["name"], wards["ward_no"])]
    return hashlib.sha1("\n".join(parts).encode()).hexdigest()[:16]


def grid_zone_id(ix: int, iy: int) -> str:
    return f"G{int(ix)}_{int(iy)}"


def build_grid(cells, wards_geo: gpd.GeoDataFrame, cell: int = GRID_CELL_M) -> gpd.GeoDataFrame:
    """cells: DataFrame with integer columns ix, iy (UTM cell indices). Cells are clipped
    to the Delhi boundary so areas are true areas inside Delhi."""
    city = wards_geo.to_crs(CRS_UTM).geometry.union_all()
    geoms = [box(ix * cell, iy * cell, (ix + 1) * cell, (iy + 1) * cell)
             for ix, iy in zip(cells["ix"], cells["iy"])]
    g = gpd.GeoDataFrame(cells.copy(), geometry=geoms, crs=CRS_UTM)
    g["geometry"] = g.geometry.intersection(city)
    g = g[~g.geometry.is_empty].copy()
    g["zone_id"] = [grid_zone_id(a, b) for a, b in zip(g["ix"], g["iy"])]
    g["name"] = g["zone_id"]
    return g.to_crs(CRS_GEO)


def area_km2(g: gpd.GeoDataFrame):
    return g.to_crs(CRS_UTM).area / 1e6
