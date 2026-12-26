"""Dated pictures of a lake for the timeline: what it looked like, and what
the detector made of it."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .overlays import BARE, PLANTS, WATER, _paint, to_web


def save_frame(folder: Path, date: str, rgb: np.ndarray, grid, classes: np.ndarray | None = None) -> dict:
    """rgb: uint8 (Y, X, 3). classes: rgba uint8 overlay on the same grid."""
    alpha = np.full((*rgb.shape[:2], 1), 255, "uint8")
    info = {"date": date, "rgb": f"{date}_rgb.png", "bounds": to_web(np.dstack([rgb, alpha]), grid, folder / f"{date}_rgb.png")}
    if classes is not None:
        info["classes"] = f"{date}_classes.png"
        to_web(classes, grid, folder / info["classes"])
    return info


def class_overlay(water, plants, boundary, clear) -> np.ndarray:
    inside = boundary & clear
    return _paint(water.shape, [(inside & ~water & ~plants, BARE, 200), (inside & plants & ~water, PLANTS, 200),
                                (inside & water, WATER, 200)])


def write_index(folder: Path, frames: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "frames.part"
    tmp.write_text(json.dumps(sorted(frames, key=lambda f: f["date"]), indent=1), encoding="utf-8")
    tmp.replace(folder / "frames.json")


def read_index(folder: Path) -> list[dict]:
    p = folder / "frames.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def _bands(flags: np.ndarray, min_len: int) -> list[tuple[int, int]]:
    idx = np.flatnonzero(flags)
    if not len(idx):
        return []
    runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
    return [(int(r[0]), int(r[-1]) + 1) for r in runs if len(r) >= min_len]


def import_before_after(lake_folder: Path, aoi) -> list[dict]:
    """Recover the two dated satellite pictures from an existing run's
    before_after.png, so the timeline has something to show before
    scripts/lake_timeline.py has downloaded a picture per year.
    Returns [] if the figure isn't laid out as expected."""
    from PIL import Image

    from ..config import DATA
    from ..geo import Grid

    png, rep = lake_folder / "before_after.png", lake_folder / "report.json"
    if not (png.exists() and rep.exists()):
        return []
    dates = json.loads(rep.read_text(encoding="utf-8")).get("before_after_dates")
    grid = Grid.for_aoi(aoi, DATA.crs, DATA.resolution_m)
    im = np.asarray(Image.open(png).convert("RGB"))
    ink = im.min(axis=2) < 250
    rows, cols = _bands(ink.mean(axis=1) > 0.5, 200), _bands(ink.mean(axis=0) > 0.5, 200)
    if not dates or len(rows) != 2 or len(cols) != 2:
        return []
    frames, folder = [], lake_folder / "timeline"
    for date, (c0, c1) in zip(dates, cols):
        r0, r1 = rows[0]
        if abs((r1 - r0) / (c1 - c0) - grid.shape[0] / grid.shape[1]) > 0.02:
            return []
        # Keep the figure's own pixels; only the pixel size changes.
        a, b, c, d, e, f = grid.transform
        h, w = r1 - r0, c1 - c0
        fine = Grid(grid.crs, (a * grid.shape[1] / w, b, c, d, e * grid.shape[0] / h, f), (h, w))
        frames.append(save_frame(folder, date, im[r0:r1, c0:c1], fine))
    write_index(folder, frames)
    return frames
