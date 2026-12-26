"""Find fresh landslides by comparing the same season in two years.

A slide strips the plants off a slope, so its scar goes from green to bare.
So do harvested fields, new roads and river banks. What tells a slide apart is
the ground: it starts on a steep slope and it goes down. So this looks for
patches of sudden plant loss, and keeps those that contain steep ground and
fall far enough for their length.

What comes out are candidates for a person to check, never a confirmed slide.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage

from ..processing.indices import normalized_difference

MIN_BEFORE = 0.45       # it was clearly covered in plants...
MAX_AFTER = 0.40        # ...and now it is thin or gone...
MIN_DROP = 0.22         # ...by more than the season explains
STEEP_DEG = 20.0
MIN_STEEP_PX = 8        # steep ground inside the patch: where it broke away
MIN_AREA_HA = 0.5
MIN_FALL_M = 40.0       # top to bottom
MIN_GRADE = 0.12        # fall over length; river banks and flat fields stay far below
JOIN_PX = 2


def greenness(bands: dict) -> np.ndarray:
    return normalized_difference(bands["B08"], bands["B04"])


def plant_loss(before: dict, after: dict) -> tuple[np.ndarray, np.ndarray, float]:
    """(loss mask, drop, seasonal shift). The scene's own median change is
    taken off first: a drier year makes everything a little less green."""
    b, a = greenness(before), greenness(after)
    seen = np.isfinite(b) & np.isfinite(a)
    green = seen & (b >= MIN_BEFORE)
    shift = float(np.median((b - a)[green])) if green.any() else 0.0
    drop = np.where(seen, b - a - max(shift, 0.0), 0.0).astype("float32")
    # Snow and water also have low greenness; neither is a scar.
    with np.errstate(invalid="ignore"):
        snow = normalized_difference(after["B03"], after["B11"]) > 0.4
        water = (normalized_difference(after["B03"], after["B08"]) > 0.0) & (after["B08"] < 0.12)
    loss = green & (a <= MAX_AFTER) & (drop >= MIN_DROP) & ~snow & ~water
    return ndimage.binary_opening(loss, np.ones((2, 2))), drop, shift


def find_slides(loss, drop, dem, slope, grid, built=None) -> tuple[list[dict], np.ndarray]:
    """[(facts about each candidate)], biggest first, and a label picture."""
    grown = ndimage.binary_dilation(loss, iterations=JOIN_PX)
    lab, _ = ndimage.label(grown, np.ones((3, 3)))
    lab = np.where(loss, lab, 0)
    ha, out, keep = grid.pixel_area_m2 / 1e4, [], np.zeros(lab.shape, "int32")
    if built is not None:
        to_built = ndimage.distance_transform_edt(~built) * grid.res if built.any() else np.full(lab.shape, np.inf)
    for n, w in enumerate(ndimage.find_objects(lab), 1):
        if w is None:
            continue
        m = lab[w] == n
        size = float(m.sum()) * ha
        steep = m & (slope[w] >= STEEP_DEG)
        if size < MIN_AREA_HA or steep.sum() < MIN_STEEP_PX:
            continue
        z = np.where(m, dem[w], np.nan)
        fall = float(np.nanpercentile(z, 99) - np.nanpercentile(z, 1))
        rr, cc = np.nonzero(m)
        top = int(np.nanargmax(z))
        tr, tc = np.unravel_index(top, z.shape)
        low = np.unravel_index(int(np.nanargmin(z)), z.shape)
        length = max(np.hypot(np.ptp(rr) + 1, np.ptp(cc) + 1) * grid.res, 1.0)
        if fall < MIN_FALL_M or fall / length < MIN_GRADE:
            continue
        mean_drop, steepness = float(drop[w][m].mean()), float(steep.sum() / m.sum())
        sure = (mean_drop >= 0.35) + (steepness >= 0.5) + (size >= 1.0) + (length / np.sqrt(m.sum() * grid.pixel_area_m2) >= 1.8)
        r, c = tr + w[0].start, tc + w[1].start
        lon, lat = grid.pixel_to_lonlat(r, c)
        llon, llat = grid.pixel_to_lonlat(low[0] + w[0].start, low[1] + w[1].start)
        row = {"area_ha": round(size, 2), "fall_m": round(fall), "length_m": round(length),
               "slope_deg": round(float(np.median(slope[w][steep])), 1), "drop": round(mean_drop, 2),
               "evidence": "strong" if sure >= 3 else "fair" if sure == 2 else "weak",
               "lat": round(float(lat), 6), "lon": round(float(lon), 6),
               "foot_lat": round(float(llat), 6), "foot_lon": round(float(llon), 6)}
        if built is not None:
            pad = int(250 / grid.res) + 1
            ww = tuple(slice(max(s.start - pad, 0), s.stop + pad) for s in w)
            near = ndimage.distance_transform_edt(lab[ww] != n) * grid.res <= 250
            row["built_near_ha"] = round(float((near & built[ww]).sum()) * ha, 2)
            d = float(to_built[w][m].min())
            row["to_built_m"] = round(d) if np.isfinite(d) else None
        out.append(row)
        keep[w][m] = len(out)
    order = sorted(range(len(out)), key=lambda i: -out[i]["area_ha"])
    rank = np.zeros(len(out) + 1, "int32")
    for new, old in enumerate(order, 1):
        rank[old + 1] = new
    return [out[i] for i in order], rank[keep]


def steep_above_homes(dem, slope, built, grid, reach_m: float = 500, min_slope: float = 25, min_rise: float = 30) -> np.ndarray:
    """Steep ground within reach_m of buildings and above them: where a
    failure would matter most. Terrain only; it says nothing about rock or soil."""
    if not built.any():
        return np.zeros(slope.shape, bool)
    d, (ri, ci) = ndimage.distance_transform_edt(~built, return_indices=True)
    return (slope >= min_slope) & (d * grid.res <= reach_m) & (dem - dem[ri, ci] >= min_rise)
