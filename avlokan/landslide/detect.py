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


def downstream(dem: np.ndarray) -> np.ndarray:
    """For every pixel, the index of the one its water runs to (itself at the
    edge of the map). Hollows are filled on the way, so a small pit in the
    elevation data can't stop a river (priority flood, Barnes et al. 2014)."""
    import heapq

    h, w = dem.shape
    z = np.nan_to_num(dem, nan=float(np.nanmax(dem))).astype(float).ravel().tolist()
    to = list(range(h * w))
    done = bytearray(h * w)
    heap = []
    for r in range(h):
        for c in ((0, w - 1) if 0 < r < h - 1 else range(w)):
            i = r * w + c
            done[i] = 1
            heap.append((z[i], i))
    heapq.heapify(heap)
    around = (-w - 1, -w, -w + 1, -1, 1, w - 1, w, w + 1)
    while heap:
        level, i = heapq.heappop(heap)
        c = i % w
        for d in around:
            j = i + d
            if 0 <= j < h * w and abs(j % w - c) <= 1 and not done[j]:
                done[j] = 1
                to[j] = i
                heapq.heappush(heap, (max(z[j], level), j))
    return np.asarray(to, "int64")


def path_down(to: np.ndarray, start: tuple[int, int], width: int, res: float, max_m: float = 8000) -> np.ndarray:
    """[(row, col)] of the water's way from a point, at most max_m long."""
    i, out, m = start[0] * width + start[1], [], 0.0
    while m <= max_m:
        out.append(divmod(int(i), width))
        j = int(to[i])
        if j == i:
            break
        m += res * (1.414 if (j // width != i // width and j % width != i % width) else 1.0)
        i = j
    return np.asarray(out)


def follow(slides: list[dict], labels: np.ndarray, loss: np.ndarray, dem: np.ndarray, grid, built=None,
           reach_m: float = 150, homes_m: float = 100, max_gap_m: float = 1500) -> tuple[list[dict], np.ndarray]:
    """Follow the water downhill from each slide.

    Debris from a slide runs along the stream below it, often for kilometres
    over ground far too flat to be a slide itself, and that is where people
    live. Bare patches along the way are added to the slide as its debris
    run, and buildings close to the way are counted whether debris reached
    them or not: those are the homes to warn first.
    """
    if not slides:
        return slides, labels
    w, res, ha = loss.shape[1], grid.res, grid.pixel_area_m2 / 1e4
    to = downstream(dem)
    bits, _ = ndimage.label(ndimage.binary_dilation(loss, iterations=JOIN_PX), np.ones((3, 3)))
    bits = np.where(loss, bits, 0)
    size = np.bincount(bits.ravel())
    labels, gone, out = labels.copy(), set(), []
    for n, s in enumerate(slides, 1):
        if n in gone:
            continue
        mine = labels == n
        r, c = np.nonzero(mine)
        low = int(np.argmin(dem[r, c]))
        way = path_down(to, (int(r[low]), int(c[low])), w, res)
        step = np.r_[0, np.cumsum(np.hypot(*np.diff(way, axis=0).T))] * res
        line = np.zeros(loss.shape, bool)
        line[way[:, 0], way[:, 1]] = True
        dist, (ir, ic) = ndimage.distance_transform_edt(~line, return_indices=True)
        dist = dist * res
        at = np.full(loss.shape, -1.0)
        at[way[:, 0], way[:, 1]] = step                              # metres down the stream
        along = at[ir, ic]
        touch = (dist <= reach_m) & loss & ~mine
        reached, debris = 0.0, np.zeros(loss.shape, bool)
        ids = [int(k) for k in np.unique(bits[touch]) if k and size[k] * ha >= 0.3]
        for k in sorted(ids, key=lambda k: float(along[(bits == k) & touch].min())):
            patch = bits == k
            if float(along[patch & touch].min()) - reached > max_gap_m:
                break                                                # too far on to be the same event
            debris |= patch
            reached = max(reached, float(along[patch & touch].max()))
        for k in np.unique(labels[debris]):
            if k and k != n:
                gone.add(int(k))                                     # a lower piece of this one, not another slide
        labels[debris] = n
        end = way[int(np.searchsorted(step, reached).clip(0, len(way) - 1))]
        elon, elat = grid.pixel_to_lonlat(end[0], end[1])
        if reached:
            s = dict(s) | {"foot_lat": round(float(elat), 6), "foot_lon": round(float(elon), 6)}
        row = dict(s) | {"debris_ha": round(float((debris & ~mine).sum()) * ha, 2), "run_m": round(reached)}
        if built is not None:
            here = built & (dist <= homes_m)
            row["path_built_ha"] = round(float(here.sum()) * ha, 2)
            row["first_built_m"] = round(float(along[here].min())) if here.any() else None
            whole = mine | debris
            row["built_near_ha"] = round(float((built & (ndimage.distance_transform_edt(~whole) * res <= 250)).sum()) * ha, 2)
        row["way"] = [[round(float(a), 5), round(float(b), 5)] for b, a in
                      zip(*grid.pixel_to_lonlat(way[::8, 0], way[::8, 1]))]
        out.append(row | {"old": n})
    final = np.zeros_like(labels)
    out.sort(key=lambda q: -(q["area_ha"] + q["debris_ha"]))
    for i, q in enumerate(out, 1):
        final[labels == q.pop("old")] = i
    return out, final


def steep_above_homes(dem, slope, built, grid, reach_m: float = 500, min_slope: float = 25, min_rise: float = 30) -> np.ndarray:
    """Steep ground within reach_m of buildings and above them: where a
    failure would matter most. Terrain only; it says nothing about rock or soil."""
    if not built.any():
        return np.zeros(slope.shape, bool)
    d, (ri, ci) = ndimage.distance_transform_edt(~built, return_indices=True)
    return (slope >= min_slope) & (d * grid.res <= reach_m) & (dem - dem[ri, ci] >= min_rise)
