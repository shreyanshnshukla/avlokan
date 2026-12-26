"""Cloud-free yearly composites from Sentinel-2.

One clear image per year is what construction detection needs: take every
scene in the dry season (Jan-Apr in Indore, fewest clouds and no monsoon
greenery), mask clouds/shadows per pixel, and keep the median. Median
ignores leftover haze and odd one-off values.
"""

from __future__ import annotations

import numpy as np

from ..config import SCL_CLEAR_CLASSES
from ..processing.indices import BOA_OFFSET, BOA_QUANTIFICATION, OFFSET_BASELINE

COMPOSITE_BANDS = ("B02", "B03", "B04", "B08", "B11", "B12")
DRY_SEASON = (1, 4)  # months, inclusive


def median_composite(dn: np.ndarray, scl: np.ndarray, baselines, min_obs: int = 2) -> tuple[np.ndarray, np.ndarray]:
    """Per-pixel median reflectance over clear observations.

    dn:  (T, Y, X) digital numbers for one band
    scl: (T, Y, X) scene classification
    baselines: processing baseline per time step (removes the 2022 offset)
    Returns (median reflectance (Y, X) float32 with NaN where < min_obs
    clear looks, count of clear looks (Y, X)).
    """
    dn = np.asarray(dn, dtype="float32")
    off = np.where(np.asarray(baselines, dtype="float32") >= OFFSET_BASELINE, BOA_OFFSET, 0.0)
    refl = (dn - off[:, None, None]) / BOA_QUANTIFICATION
    clear = np.isin(scl, SCL_CLEAR_CLASSES) & (dn > 0)
    refl = np.where(clear, np.clip(refl, 0, 1), np.nan)
    n = clear.sum(axis=0)
    with np.errstate(all="ignore"):
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN columns
            med = np.nanmedian(refl, axis=0).astype("float32")
    med[n < min_obs] = np.nan
    return med, n.astype("int16")


def select_scenes(items, bbox, max_scenes: int = 8, min_coverage: float = 0.6) -> list[list]:
    """The clearest acquisition days, each as the list of its tiles.

    A median settles after a handful of clear looks, so downloading every
    scene of a season mostly buys waiting time. Days are ranked by cloud plus
    how much of the area they miss, because satellite passes can clip it.
    Returned oldest first.
    """
    from shapely.geometry import box, shape
    from shapely.ops import unary_union

    area = box(*bbox)
    days: dict = {}
    for it in items:
        days.setdefault(it.datetime.date(), []).append(it)
    ranked = []
    for day, tiles in days.items():
        geoms = [shape(t.geometry) for t in tiles if t.geometry]
        cover = unary_union(geoms).intersection(area).area / area.area if geoms else 1.0
        if cover < min_coverage:
            continue
        cloud = float(np.mean([t.properties.get("eo:cloud_cover", 100) for t in tiles]))
        ranked.append((cloud + 100 * (1 - cover), day, tiles))
    best = sorted(ranked, key=lambda r: (r[0], r[1]))[:max_scenes]
    return [tiles for _, _, tiles in sorted(best, key=lambda r: r[1])]


def fetch_scene(tiles, aoi, path, bands, load=None, tries: int = 4, wait_s: float = 5.0, log=print):
    """Download one acquisition day to `path` unless it is already there.

    Each scene is its own file, so an interrupted run resumes where it
    stopped, and each one is signed just before it is read, so no download
    outlives its access token.
    """
    import time

    if path.exists():
        return path
    if load is None:
        from .stac import fresh_stack as load
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, tries + 1):
        try:
            ds = load(tiles, aoi, bands=bands).isel(time=0).load()
            break
        except Exception as e:
            if attempt == tries:
                raise
            log(f"    {type(e).__name__}, retrying ({attempt}/{tries - 1})")
            time.sleep(wait_s * attempt)
    part = path.with_name(path.stem + ".part.npz")
    np.savez_compressed(part, __baseline__=float(ds["processing_baseline"].values),
                        **{b: np.asarray(ds[b].values) for b in bands})
    part.replace(path)
    return path


def composite_from_files(paths, bands=COMPOSITE_BANDS, block_rows: int = 512) -> tuple[dict, np.ndarray]:
    """Median composite from saved scenes, one band at a time, in strips."""
    def read(band):
        out = []
        for p in paths:
            with np.load(p) as z:
                out.append(z[band])
        return np.stack(out)

    pb = []
    for p in paths:
        with np.load(p) as z:
            pb.append(float(z["__baseline__"]))
    scl = read("SCL")
    _, ny, nx = scl.shape
    out, count = {}, np.zeros((ny, nx), dtype="int16")
    for b in bands:
        dn = read(b)
        med = np.empty((ny, nx), dtype="float32")
        for r in range(0, ny, block_rows):
            sl = slice(r, r + block_rows)
            med[sl], count[sl] = median_composite(dn[:, sl], scl[:, sl], pb)
        out[b] = med
    return out, count


def greenest(paths) -> np.ndarray:
    """The highest greenness any clear image of the period shows. A new scar
    stays bare in every image; snow, haze or a shadow is gone in the next."""
    from ..processing.indices import normalized_difference, to_reflectance
    from ..processing.water import clear_mask

    best = None
    for p in paths:
        with np.load(p) as z:
            pb = float(z["__baseline__"])
            red, nir = (np.asarray(to_reflectance(z[k].astype("float32"), pb)) for k in ("B04", "B08"))
            v = np.where(clear_mask(z["SCL"]) & (z["B04"] > 0), normalized_difference(nir, red), np.nan)
        best = v if best is None else np.fmax(best, v)
    return best.astype("float32")


def yearly_composite(aoi, year: int, season=DRY_SEASON, max_cloud: float = 40.0, max_scenes: int = 8,
                     cache_dir="outputs/composites/scenes", keep_scenes: bool = False, log=print):
    """Search, download and composite one year.
    Returns (bands dict, count, Grid, n_scenes)."""
    import shutil
    from pathlib import Path

    from ..config import DATA
    from ..geo import Grid
    from .stac import search_scenes

    m0, m1 = season
    end_day = 30 if m1 in (4, 6, 9, 11) else (28 if m1 == 2 else 31)
    items = search_scenes(aoi, f"{year}-{m0:02d}-01", f"{year}-{m1:02d}-{end_day}", max_cloud)
    chosen = select_scenes(items, aoi.bbox, max_scenes)
    if not chosen:
        raise RuntimeError(f"No scenes for {aoi.name} in {year} months {m0}-{m1}")
    folder = Path(cache_dir) / f"{aoi.key}_{year}"
    paths = []
    for i, tiles in enumerate(chosen, 1):
        day = tiles[0].datetime.date()
        path = folder / f"{day}.npz"
        log(f"  scene {i}/{len(chosen)}  {day}" + ("  already downloaded" if path.exists() else ""))
        paths.append(fetch_scene(tiles, aoi, path, COMPOSITE_BANDS + ("SCL",), log=log))
    bands, count = composite_from_files(paths)
    if not keep_scenes:
        shutil.rmtree(folder, ignore_errors=True)
    return bands, count, Grid.for_aoi(aoi, DATA.crs, DATA.resolution_m), len(paths)


def stack_bands(bands: dict, order=COMPOSITE_BANDS) -> np.ndarray:
    """dict of (Y, X) -> (C, Y, X) float32 in a fixed band order."""
    return np.stack([bands[b] for b in order]).astype("float32")
