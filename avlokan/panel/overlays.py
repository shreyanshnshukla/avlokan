"""Result layers -> pictures the web map can place correctly.

Our grids are UTM; web maps are Web Mercator. Over a city the two are rotated
enough to shift the corners by more than 100 m, so layers are reprojected
rather than just stretched between corners.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

WATER, PLANTS, BARE = (31, 111, 168), (92, 143, 58), (201, 163, 107)
RISK = {1: (242, 193, 78), 2: (200, 55, 45)}
# One hue, light to dark: later construction is darker.
YEAR_RAMP = [(251, 214, 186), (245, 170, 138), (232, 119, 98), (205, 70, 68), (160, 32, 50), (104, 14, 38)]


def to_web(rgba: np.ndarray, grid, png: Path) -> list[list[float]]:
    """Write a PNG in Web Mercator; returns [[south, west], [north, east]]."""
    from PIL import Image
    from pyproj import Transformer
    from rasterio.transform import array_bounds
    from rasterio.warp import Resampling, calculate_default_transform, reproject

    h, w = rgba.shape[:2]
    src = grid.affine()
    dst, dw, dh = calculate_default_transform(grid.crs, "EPSG:3857", w, h, *array_bounds(h, w, src))
    out = np.zeros((dh, dw, 4), "uint8")
    for i in range(4):
        reproject(rgba[..., i], out[..., i], src_transform=src, src_crs=grid.crs, dst_transform=dst,
                  dst_crs="EPSG:3857", resampling=Resampling.nearest)
    png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out).save(png)
    west, south, east, north = array_bounds(dh, dw, dst)
    ll = Transformer.from_crs("EPSG:3857", "EPSG:4326", always_xy=True).transform
    (lon0, lat0), (lon1, lat1) = ll(west, south), ll(east, north)
    return [[round(lat0, 6), round(lon0, 6)], [round(lat1, 6), round(lon1, 6)]]


def _paint(shape, parts) -> np.ndarray:
    out = np.zeros((*shape, 4), "uint8")
    for mask, colour, alpha in parts:
        out[mask] = (*colour, alpha)
    return out


def year_colours(years) -> dict[int, tuple]:
    years = sorted(years)
    if len(years) == 1:
        return {years[0]: YEAR_RAMP[3]}
    ramp = np.array(YEAR_RAMP, float)
    pos = np.linspace(0, len(ramp) - 1, len(years))
    return {y: tuple(int(round(np.interp(p, range(len(ramp)), ramp[:, c]))) for c in range(3)) for y, p in zip(years, pos)}


def _cached(cache: Path, source: Path, name: str, make):
    from ..geo import load_layers

    png, meta = cache / f"{name}.png", cache / f"{name}.json"
    if meta.exists() and png.exists() and meta.stat().st_mtime >= source.stat().st_mtime:
        return json.loads(meta.read_text(encoding="utf-8"))
    grid, layers = load_layers(source)
    rgba, info = make(layers)
    info |= {"file": png.name, "bounds": to_web(rgba, grid, png)}
    meta.write_text(json.dumps(info), encoding="utf-8")
    return info


def hill_layers(folder: Path, cache: Path) -> list[dict]:
    src = folder / "landslide" / "slides.npz"
    if not src.exists():
        return []

    def fresh(layers):
        from scipy import ndimage

        m = layers.get("latest_slides", np.zeros(layers["steep_above_homes"].shape)) > 0
        ring = ndimage.binary_dilation(m, iterations=2) & ~ndimage.binary_dilation(m)  # an outline, so the ground stays visible
        return (_paint(m.shape, [(ring, (255, 60, 45), 255)]),
                {"id": "slides", "name": "Possible new landslides", "key": [{"label": "Around ground that lost its plants", "colour": [200, 55, 45]}]})

    def steep(layers):
        m = layers["steep_above_homes"].astype(bool)
        return (_paint(m.shape, [(m, (242, 193, 78), 130)]),
                {"id": "steep", "name": "Steep slopes above buildings",
                 "key": [{"label": "25 degrees or more", "colour": [242, 193, 78]}]})
    return [_cached(cache, src, "slides", fresh), _cached(cache, src, "steep", steep)]


def city_layers(folder: Path, cache: Path) -> list[dict]:
    """Every layer this place has results for, built once per result file."""
    def cached(source, name, make):
        return _cached(cache, source, name, make)

    out = []
    src = folder / "construction" / "construction.npz"
    if src.exists():
        def build(layers):
            first = layers["first_built_year"]
            years = sorted(int(y) for y in np.unique(first) if y > 0)
            col = year_colours(years) if years else {}
            parts = [(first == -1, (150, 150, 150), 90)] + [(first == y, c, 235) for y, c in col.items()]
            key = [{"label": "Built before", "colour": [150, 150, 150]}] + [
                {"label": str(y), "colour": list(c)} for y, c in col.items()]
            return _paint(first.shape, parts), {"id": "construction", "name": "New construction", "key": key}
        out.append(cached(src, "construction", build))
    src = folder / "flood" / "flood.npz"
    if src.exists():
        def risk(layers):
            c = layers["risk_class"]
            return (_paint(c.shape, [(c == k, v, 120) for k, v in RISK.items()]),
                    {"id": "risk", "name": "Flood risk", "key": [{"label": "High", "colour": list(RISK[2])},
                                                                {"label": "Medium", "colour": list(RISK[1])}]})

        def freq(layers):
            f = np.nan_to_num(layers["flood_frequency"])
            out_ = np.zeros((*f.shape, 4), "uint8")
            wet = f > 0
            out_[wet] = (*WATER, 0)
            out_[..., 3][wet] = np.clip(90 + 165 * f[wet] / 0.3, 90, 255).astype("uint8")
            return out_, {"id": "flooded", "name": "Flooded in past monsoons",
                          "key": [{"label": "Darker = flooded more often", "colour": list(WATER)}]}
        out += [cached(src, "risk", risk), cached(src, "flooded", freq)]
    return out
