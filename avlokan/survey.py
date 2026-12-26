"""Survey a lake one image at a time, and only fetch what is new.

The original pipeline loads every image since 2017 into one stack, so adding
yesterday's image means downloading nine years again. With a fixed lake
outline each image can be measured on its own, so here every result is saved
as soon as it exists: stopping loses nothing, and an update takes minutes.
"""

from __future__ import annotations

import csv
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

from .analysis.timeseries import COLUMNS, flag_outliers, scene_water, season_of
from .config import AOI, DATA
from .geo import Grid, load_layers, save_layers
from .places import lake_at
from .processing.lake import boundary_from_jrc, composition

NOTE = "JRC Global Surface Water, occurrence >= 5%"
ROW = [c for c in COLUMNS if c != "outlier"]
MIN_LAKE_CLEAR = 0.98


class NoLakeHere(RuntimeError):
    pass


def measure_scene(scene, boundary: np.ndarray, date) -> dict:
    """One table row for one image. `usable` here means cloud-free enough;
    outliers are judged later, against neighbouring dates."""
    r = scene_water(scene, method="lake", boundary=boundary)
    comp = composition(r["mask"], r["veg"], r["clear"], boundary, DATA.resolution_m**2 / 10_000.0)
    lake_clear = comp["boundary_clear_fraction"]
    d = pd.Timestamp(date).normalize()
    return {"date": d, "water_ha": r["water_ha"],
            **{k: comp[k] for k in ("open_water_ha", "vegetated_ha", "bare_ha", "lake_extent_ha")},
            "valid_fraction": round(r["valid_fraction"], 3), "lake_clear_fraction": round(lake_clear, 3),
            "threshold": round(r["threshold"], 3),
            "usable": bool(r["valid_fraction"] >= DATA.min_valid_fraction and lake_clear >= MIN_LAKE_CLEAR),
            "season": season_of(d.month), "year": d.year}


def _read_rows(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"])
    for c in ("usable", "outlier"):
        if c in df and df[c].dtype != bool:
            df[c] = df[c].astype(str).str.lower().eq("true")
    return df


def known_rows(folder: Path, boundary_ha: float) -> pd.DataFrame:
    """Rows from earlier runs that were measured exactly the same way."""
    parts = []
    table, rep = folder / "water_timeseries.csv", folder / "report.json"
    if table.exists() and rep.exists():
        r = json.loads(rep.read_text(encoding="utf-8"))
        if (r.get("method") == "lake" and r.get("index", "mndwi") == "mndwi"
                and abs((r.get("lake_boundary_ha") or 0) - boundary_ha) < 0.02):
            old = _read_rows(table)
            old["usable"] |= old["outlier"]  # undo the outlier step; it is redone on the full record
            parts.append(old[ROW])
    if (folder / "new_images.csv").exists():
        parts.append(_read_rows(folder / "new_images.csv")[ROW])
    if not parts:
        return pd.DataFrame(columns=ROW)
    return pd.concat(parts).drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)


def lake_outline(aoi: AOI, folder: Path, grid: Grid) -> np.ndarray:
    path = folder / "outline.npz"
    if path.exists():
        g, layers = load_layers(path)
        if g == grid:
            return layers["outline"]
    from .data.stac import load_jrc_occurrence

    outline = boundary_from_jrc(load_jrc_occurrence(aoi, grid))
    if aoi.seed:
        outline = lake_at(outline, grid, *aoi.seed)
    if outline.sum() < 50:
        raise NoLakeHere(f"No lake found inside the frame for {aoi.name}. Its position in avlokan/config.py is off.")
    save_layers(path, grid, outline=outline)
    return outline


def update_lake(aoi: AOI, out_dir: str | Path, start: str, end: str, workers: int = 4, tries: int = 3,
                log=print) -> dict:
    """Fetch and measure every image not already in the record, then rewrite
    the table, summary, charts and report."""
    from .data.stac import dedupe_by_day, fresh_stack, search_scenes
    from .pipeline import write_outputs

    folder = Path(out_dir) / aoi.key
    folder.mkdir(parents=True, exist_ok=True)
    grid = Grid.for_aoi(aoi, DATA.crs, DATA.resolution_m)
    outline = lake_outline(aoi, folder, grid)
    outline_ha = float(outline.sum()) * grid.pixel_area_m2 / 1e4

    rows = known_rows(folder, outline_ha)
    have = {pd.Timestamp(d).date() for d in rows["date"]}
    items = [it for it in dedupe_by_day(search_scenes(aoi, start, end)) if it.datetime.date() not in have]
    log(f"{aoi.name}: {len(have)} images already measured, {len(items)} new")
    if not items and not len(rows):
        raise RuntimeError(f"No images of {aoi.name} between {start} and {end}.")

    def one(it):
        day = it.datetime.date()
        for attempt in range(1, tries + 1):
            try:
                ds = fresh_stack([it], aoi).isel(time=0).load()
                break
            except Exception:
                if attempt == tries:
                    raise
                time.sleep(4 * attempt)
        if ds["SCL"].shape != grid.shape:
            raise RuntimeError(f"unexpected image size {ds['SCL'].shape}")
        return measure_scene(ds, outline, day)

    partial, lock, failed, new = folder / "new_images.csv", threading.Lock(), 0, []
    pool = ThreadPoolExecutor(max_workers=workers)
    try:
        jobs = {pool.submit(one, it): it.datetime.date() for it in items}
        for n, job in enumerate(as_completed(jobs), 1):
            day = jobs[job]
            try:
                row = job.result()
            except Exception as e:
                failed += 1
                log(f"{n}/{len(items)}  {day}  failed: {type(e).__name__}")
                if failed >= 10 and not new:
                    raise RuntimeError("The first ten downloads all failed. Check the internet connection.") from e
                continue
            new.append(row)
            with lock:
                fresh = not partial.exists()
                with partial.open("a", newline="", encoding="utf-8") as f:
                    w = csv.DictWriter(f, ROW)
                    if fresh:
                        w.writeheader()
                    w.writerow(row | {"date": day.isoformat()})
            log(f"{n}/{len(items)}  {day}  " + (f"{row['open_water_ha']:.0f} ha open water" if row["usable"] else "cloudy"))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)

    parts = [p for p in (rows, pd.DataFrame(new, columns=ROW)) if len(p)]  # an empty one would spoil the column types
    if not parts:
        raise RuntimeError("Nothing could be downloaded. Check the internet connection and try again.")
    ts = pd.concat(parts)
    ts["usable"] = ts["usable"].astype(bool)
    ts = flag_outliers(ts.sort_values("date").reset_index(drop=True))[COLUMNS]
    report = write_outputs(aoi, ts, {"source": "provided", "boundary_ha": outline_ha}, folder, "mndwi", "lake", NOTE)
    partial.unlink(missing_ok=True)
    if failed:
        log(f"{failed} images failed; the next update tries them again.")
    return report
