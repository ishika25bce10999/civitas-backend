"""Raster -> zone statistics helpers (pure numpy, unit-tested)."""
import numpy as np
from rasterio.features import rasterize
from rasterio.transform import from_origin


def _steps(xs, ys):
    dx = float(xs[1] - xs[0])
    dy = float(ys[0] - ys[1])      # y descends
    return dx, dy


def rasterize_zones(geoms_utm, xs, ys) -> np.ndarray:
    """Label raster: 0 = outside, i+1 = geoms_utm[i]."""
    dx, dy = _steps(xs, ys)
    tr = from_origin(xs[0] - dx / 2, ys[0] + dy / 2, dx, dy)
    shapes = ((g, i + 1) for i, g in enumerate(geoms_utm))
    return rasterize(shapes, out_shape=(len(ys), len(xs)), transform=tr, fill=0, dtype="int32")


def cell_keys(xs, ys, cell: float) -> np.ndarray:
    """Absolute grid-cell key per pixel (iy*10000+ix) from pixel-centre UTM coordinates."""
    ix = np.floor(np.asarray(xs) / cell).astype(np.int64)
    iy = np.floor(np.asarray(ys) / cell).astype(np.int64)
    return iy[:, None] * 10_000 + ix[None, :]


def split_key(key):
    key = np.asarray(key, dtype=np.int64)
    return key % 10_000, key // 10_000     # ix, iy


def grid_labels(keys: np.ndarray, inside: np.ndarray, kept_keys: np.ndarray) -> np.ndarray:
    """Map pixel cell-keys to 1..K (index into sorted kept_keys); 0 if outside Delhi / dropped."""
    pos = np.searchsorted(kept_keys, keys)
    pos = np.clip(pos, 0, len(kept_keys) - 1)
    hit = (kept_keys[pos] == keys) & inside
    return np.where(hit, pos + 1, 0).astype(np.int32)


def zonal_mean(labels: np.ndarray, values: np.ndarray, n: int) -> np.ndarray:
    v = np.asarray(values, dtype="float64")
    ok = (labels > 0) & np.isfinite(v)
    s = np.bincount(labels[ok], weights=v[ok], minlength=n + 1)[1:]
    c = np.bincount(labels[ok], minlength=n + 1)[1:]
    out = np.full(n, np.nan)
    m = c > 0
    out[m] = s[m] / c[m]
    return out


def zonal_class_pct(labels: np.ndarray, classes: np.ndarray, class_ids: dict, n: int, nodata=None) -> dict:
    """Percent of valid pixels in each class per zone. class_ids: {name: class_value}."""
    valid = labels > 0
    if nodata is not None:
        valid &= classes != nodata
    tot = np.bincount(labels[valid], minlength=n + 1)[1:].astype("float64")
    out = {}
    for name, cid in class_ids.items():
        hit = np.bincount(labels[valid & (classes == cid)], minlength=n + 1)[1:]
        pct = np.full(n, np.nan)
        m = tot > 0
        pct[m] = 100.0 * hit[m] / tot[m]
        out[name] = pct
    return out


def slope_degrees(elev: np.ndarray, res_m: float) -> np.ndarray:
    gy, gx = np.gradient(elev.astype("float64"), res_m)
    return np.degrees(np.arctan(np.hypot(gx, gy)))
