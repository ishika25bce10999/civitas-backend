"""Real-facility accessibility and protected-land overlay (from OpenStreetMap files)."""
import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer

from . import config as C

_to_utm = Transformer.from_crs(C.CRS_GEO, C.CRS_UTM, always_xy=True)


def access_scores(zones: gpd.GeoDataFrame, facilities: pd.DataFrame, types=None) -> pd.Series:
    """0-1, higher = closer to services. For each facility type: distance from the zone centroid to the
    nearest facility, converted to a percentile across Delhi's zones (closer = higher); then averaged
    over the types that exist in the data (and, if given, only `types`: those with complete city-wide coverage). Purely relative - no distance cut-off is assumed."""
    cen = zones.to_crs(C.CRS_UTM).geometry.centroid
    zx, zy = cen.x.to_numpy(), cen.y.to_numpy()
    parts = []
    for t in (types if types is not None else C.ACCESS_TYPES):
        f = facilities[facilities["facility_type"] == t].dropna(subset=["latitude", "longitude"])
        if f.empty:
            continue
        fx, fy = _to_utm.transform(f["longitude"].to_numpy(), f["latitude"].to_numpy())
        d = np.sqrt((zx[:, None] - fx[None, :]) ** 2 + (zy[:, None] - fy[None, :]) ** 2).min(axis=1)
        parts.append(1 - pd.Series(d).rank(pct=True, method="max").to_numpy() + 1 / len(d))
    if not parts:
        return pd.Series(np.nan, index=zones.index)
    return pd.Series(np.clip(np.mean(parts, axis=0), 0, 1), index=zones.index)


def protected_fraction(zones: gpd.GeoDataFrame, protected_utm_union) -> pd.Series:
    z = zones.to_crs(C.CRS_UTM)
    return z.geometry.intersection(protected_utm_union).area / z.geometry.area
