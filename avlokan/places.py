"""Where the lakes are, taken from the satellites instead of from us.

Published coordinates for Indore's lakes are rounded or simply wrong, and a
wrong frame measures the wrong ground without complaining. The JRC water
record says where water has actually been since 1984, so each lake is looked
up there, near the published position, and the frame is drawn around it.
The same record also lists every other lake in the city.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy import ndimage

from .config import AOI, AREAS, DATA, LAKES
from .geo import Grid

FOUND = Path(__file__).resolve().parents[1] / "outputs" / "lakes.json"
KEY = re.compile(r"^[a-z0-9_]{1,40}$")
MIN_HA = 8.0        # smaller ponds are too few pixels for a steady reading
JOIN_M = 60         # a road or bund across a lake doesn't make it two lakes
SEARCH_KM = 2.5     # how far a published position may be off
MARGIN_M = 350      # land shown around a lake


def _join(water: np.ndarray, px: int) -> np.ndarray:
    """Labels in which pieces closer than px pixels share a number."""
    grown = ndimage.distance_transform_edt(~water) <= px / 2 if water.any() else water
    lab, _ = ndimage.label(grown, structure=np.ones((3, 3)))
    return np.where(water, lab, 0)


def lake_at(outline: np.ndarray, grid: Grid, lat: float, lon: float, join_m: float = JOIN_M) -> np.ndarray:
    """Only the lake at this point, without its neighbours in the frame."""
    if not outline.any():
        return outline
    lab = _join(outline, round(join_m / grid.res))
    from pyproj import Transformer

    x, y = Transformer.from_crs("EPSG:4326", grid.crs, always_xy=True).transform(lon, lat)
    a, _, c, _, e, f = grid.transform
    rows, cols = np.nonzero(outline)
    i = np.argmin((rows + .5 - (y - f) / e) ** 2 + (cols + .5 - (x - c) / a) ** 2)
    return lab == lab[rows[i], cols[i]]


def find_lakes(outline: np.ndarray, grid: Grid, min_ha: float = MIN_HA) -> list[dict]:
    """Every lake in the outline, biggest first: size, extent, and a point
    that is really in the water (a centroid can fall on dry land)."""
    lab = _join(outline, round(JOIN_M / grid.res))
    out = []
    for n, where in enumerate(ndimage.find_objects(lab), 1):
        if where is None:
            continue
        mine = lab[where] == n
        ha = float(mine.sum()) * grid.pixel_area_m2 / 1e4
        if ha < min_ha:
            continue
        deep = ndimage.distance_transform_edt(np.pad(mine, 1))[1:-1, 1:-1]
        r, c = np.unravel_index(int(deep.argmax()), deep.shape)
        r0, r1, c0, c1 = where[0].start, where[0].stop, where[1].start, where[1].stop
        lon, lat = grid.pixel_to_lonlat(r0 + r, c0 + c)
        west, south = grid.pixel_to_lonlat(r1 - 1, c0)
        east, north = grid.pixel_to_lonlat(r0, c1 - 1)
        out.append({"ha": round(ha, 1), "lat": round(float(lat), 5), "lon": round(float(lon), 5),
                    "box": [round(float(v), 5) for v in (west, south, east, north)],
                    # Rivers and canals are long and thin; lakes are not.
                    "width_m": round(float(deep.max()) * 2 * grid.res),
                    "cut": bool(r0 == 0 or c0 == 0 or r1 == outline.shape[0] or c1 == outline.shape[1])})
    return sorted(out, key=lambda d: -d["ha"])


def km(lat0, lon0, lat1, lon1) -> float:
    return math.hypot((lat1 - lat0) * 110.9, (lon1 - lon0) * 111.3 * math.cos(math.radians(lat0)))


def _km_to_box(lat, lon, box) -> float:
    w, s, e, n = box
    return km(lat, lon, min(max(lat, s), n), min(max(lon, w), e))


def match(aoi: AOI, found: list[dict]) -> dict | None:
    """The lake a published position means: of those within reach, the one
    whose size and distance fit best."""
    near = [(d["ha"] / (0.4 + _km_to_box(aoi.lat, aoi.lon, d["box"])) ** 2, i) for i, d in enumerate(found)
            if _km_to_box(aoi.lat, aoi.lon, d["box"]) <= SEARCH_KM]
    return found[max(near)[1]] if near else None


def framed(aoi: AOI, d: dict) -> AOI:
    """The place with its frame drawn around the lake that was found."""
    w, s, e, n = d["box"]
    lat, lon = (s + n) / 2, (w + e) / 2
    pad = max((n - s) / 2, (e - w) / 2) + MARGIN_M / 111_000
    return replace(aoi, lat=round(lat, 5), lon=round(lon, 5), pad_deg=round(max(pad, 0.007), 5), verified=True,
                   seed=(d["lat"], d["lon"]))


def lakes(path: str | Path = FOUND) -> dict[str, AOI]:
    """Every lake that can be surveyed: ours, in their corrected places, then
    the others found in the city."""
    out = dict(LAKES)
    path = Path(path)
    if not path.exists():
        return out
    for row in json.loads(path.read_text(encoding="utf-8"))["lakes"]:
        key = row["key"]
        if not KEY.match(key) or key in AREAS:
            continue
        base = LAKES.get(key) or AOI(key=key, name=row["name"], lat=row["lat"], lon=row["lon"], pad_deg=0.01, tags=("found",))
        out[key] = base if base.verified else framed(base, row)
    return out


def locate(path: str | Path = FOUND, load=None, log=print) -> list[dict]:
    """Look all lakes up in the water record and save where they are. Names
    typed into the file by hand are kept on the next run."""
    from .processing.lake import boundary_from_jrc

    if load is None:
        from .data.stac import load_jrc_occurrence as load
    path = Path(path)
    named = {}
    if path.exists():
        named = {r["key"]: r["name"] for r in json.loads(path.read_text(encoding="utf-8"))["lakes"]}

    def look(aoi):
        grid = Grid.for_aoi(aoi, DATA.crs, DATA.resolution_m)
        return find_lakes(boundary_from_jrc(load(aoi, grid)), grid)

    rows, taken = [], []
    reach = SEARCH_KM / 111 + 0.02
    for key, aoi in LAKES.items():
        got = look(replace(aoi, pad_deg=aoi.pad_deg + reach))
        d = match(aoi, [x for x in got if not any(km(x["lat"], x["lon"], t["lat"], t["lon"]) < .3 for t in taken)])
        if d is None:
            log(f"{aoi.name}: no lake in the water record within {SEARCH_KM} km of where it should be")
            continue
        moved = km(aoi.lat, aoi.lon, d["lat"], d["lon"])
        log(f"{aoi.name}: {d['ha']:.0f} ha at {d['lat']:.4f}, {d['lon']:.4f}, {moved:.1f} km from where we first looked")
        taken.append(d)
        rows.append({"key": key, "name": aoi.name, **d})
    for area in AREAS.values():
        others = [d for d in look(area) if d["width_m"] >= 120 and not d["cut"]
                  and not any(_km_to_box(d["lat"], d["lon"], t["box"]) == 0 for t in taken)]
        for d in others:
            key = f"lake_{round(d['lat'] * 1000)}_{round(d['lon'] * 1000)}"
            rows.append({"key": key, "name": named.get(key) or f"Lake near {d['lat']:.3f}, {d['lon']:.3f}", **d})
        log(f"{area.name}: {len(others)} other lakes of {MIN_HA:.0f} ha or more")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"source": "JRC Global Surface Water, water seen in 5% of months or more since 1984",
                               "lakes": rows}, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return rows
