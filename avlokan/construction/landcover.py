"""Yearly built-up maps from a published land-cover product.

Impact Observatory / Esri / Microsoft "10m Annual Land Use Land Cover (9-class)
V2" already classifies every 10 m pixel on Earth for each year, 2017-2023, and
sits on Planetary Computer (CC BY 4.0). One small file per year instead of a
season of raw imagery, so a whole city takes minutes. It is the quickest route
to a first construction map, and the bar our own U-Net has to beat. For 2024
onwards you still need composites plus the U-Net or the index baseline.
"""

from __future__ import annotations

import numpy as np

COLLECTION = "io-lulc-annual-v02"
YEARS = range(2017, 2024)
BUILT, NO_DATA, CLOUD = 7, 0, 10


def split_classes(classes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(built-up mask, observed mask) from a class map."""
    c = np.asarray(classes)
    ok = (c != NO_DATA) & (c != CLOUD)
    return (c == BUILT) & ok, ok


def merge_tiles(tiles: list[np.ndarray]) -> np.ndarray:
    """Overlay tiles on one grid; later tiles only fill what is still empty."""
    out = np.array(tiles[0], copy=True)
    for t in tiles[1:]:
        gap = out == NO_DATA
        out[gap] = t[gap]
    return out


def load_landcover(aoi, grid, year: int) -> np.ndarray:
    import planetary_computer
    from odc.stac import load as odc_load

    from ..data.stac import open_catalog, refresh_asset_tokens

    if year not in YEARS:
        raise ValueError(f"land cover covers {YEARS[0]}-{YEARS[-1]}, not {year}")
    # Mid-year window: items span 1 Jan to the next 1 Jan, so asking for the
    # full year would also match the neighbouring one.
    items = list(open_catalog().search(collections=[COLLECTION], bbox=aoi.bbox,
                                       datetime=f"{year}-06-01/{year}-06-30").items())
    if not items:
        raise RuntimeError(f"no {year} land cover for {aoi.name}")
    refresh_asset_tokens()
    tiles = []
    for it in items:
        ds = odc_load([it], bands=["data"], geobox=grid.to_geobox(), resampling="nearest",
                      patch_url=planetary_computer.sign)
        arr = np.asarray(ds["data"].values)
        tiles.append(arr[0] if arr.ndim == 3 else arr)
    return merge_tiles(tiles)
