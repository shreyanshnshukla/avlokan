"""Bring the public lake page up to date. Runs on GitHub every few hours.

    python scripts/update_lakes.py --offline      publish what is already measured
    python scripts/update_lakes.py                and add any new satellite images

It starts from what the live site has, or from lakes/ in this repository the
first time, measures only images it hasn't seen, and puts the result in
_site/data/lakes. A lake whose update fails keeps its last record.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from avlokan.lakes_page import ORDER, SEED, clear_rows, publish_picture, read, write_index  # noqa: E402

FILES = ("water_timeseries.csv", "report.json", "outline.npz")


def begin(key: str, folder: Path, get=None) -> str:
    """The newest record we have: the live site's, unless this repository's is newer."""
    folder.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        shutil.copy2(SEED / key / f, folder / f)
    if get is None:
        return "repository"
    try:
        with tempfile.TemporaryDirectory() as t:
            live = Path(t)
            for f in FILES[:2]:
                (live / f).write_bytes(get(f"data/lakes/{key}/{f}"))
            new, own = read(live), read(folder)
            if new["date"] <= own["date"] or new["images"] < own["images"] or abs(new["outline_ha"] - own["outline_ha"]) > 0.05:
                return "repository"
            for f in FILES[:2]:
                shutil.copy2(live / f, folder / f)
        return "live site"
    except Exception:       # not published yet, or unreachable
        return "repository"


def from_live(path: str) -> bytes:
    import requests
    from build_site import LIVE

    r = requests.get(LIVE + path, timeout=30)
    r.raise_for_status()
    return r.content


def frame_of(aoi, folder: Path):
    """The lake exactly as its record was measured. The finder may have moved
    the frame since avlokan/config.py was written, and another frame would
    mean another outline and a record that doesn't fit."""
    import json
    from dataclasses import replace

    w, s, e, n = json.loads((folder / "report.json").read_text(encoding="utf-8"))["bbox"]
    out = replace(aoi, lon=(w + e) / 2, lat=(s + n) / 2, pad_deg=(e - w) / 2)
    if any(abs(a - b) > 1.5e-5 for a, b in zip(out.bbox, (w, s, e, n))):
        raise RuntimeError(f"{aoi.key}: the frame can't be rebuilt from its report")
    return out


def newest_picture(aoi, folder: Path, web: Path, get) -> None:
    """A picture of the latest day that was clear across the whole frame."""
    import numpy as np
    import pandas as pd

    ts = pd.read_csv(folder / "water_timeseries.csv", parse_dates=["date"])
    ok = clear_rows(ts)
    day = ok[ok["valid_fraction"] >= 0.97]["date"].max().date()
    have = max((p.stem for p in (web / aoi.key).glob("*.jpg")), default="")
    if str(day) <= have:
        return
    out = folder / f"{day}.jpg"
    try:
        out.write_bytes(get(f"data/lakes/{aoi.key}/{day}.jpg"))
        return
    except Exception:
        pass
    from avlokan.config import DATA
    from avlokan.data.stac import dedupe_by_day, fresh_stack, search_scenes
    from avlokan.geo import Grid
    from avlokan.panel.frames import save_frame
    from avlokan.viz.plots import rgb

    items = [it for it in dedupe_by_day(search_scenes(aoi, day, day + timedelta(days=1), max_cloud=101)) if it.datetime.date() == day]
    scene = fresh_stack(items, aoi).isel(time=0).load()
    with tempfile.TemporaryDirectory() as t:
        f = save_frame(Path(t), str(day), (rgb(scene) * 255).astype(np.uint8), Grid.for_aoi(aoi, DATA.crs, DATA.resolution_m))
        publish_picture(Path(t) / f["rgb"], out)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=str(ROOT / "_site"))
    p.add_argument("--offline", action="store_true")
    a = p.parse_args()
    data, web = Path(a.out) / "data" / "lakes", ROOT / "web" / "lakes"
    if data.exists():
        shutil.rmtree(data)
    for key in ORDER:
        print(key, "from the", begin(key, data / key, None if a.offline else from_live), flush=True)
    write_index(data, web)
    if a.offline:
        return 0

    from avlokan.places import lakes
    from avlokan.survey import update_lake

    known, failed = lakes(ROOT / "none.json"), 0
    for key in ORDER:
        folder, safe = data / key, Path(tempfile.mkdtemp())
        shutil.copytree(folder, safe, dirs_exist_ok=True)
        try:
            before, aoi = read(folder), frame_of(known[key], folder)
            since = date.fromisoformat(before["date"]) - timedelta(days=45)
            update_lake(aoi, data, str(since), str(date.today()), log=lambda m: print("  ", m, flush=True))
            if read(folder)["images"] < before["images"]:
                raise RuntimeError("the new record is shorter than the old one")
            newest_picture(aoi, folder, web, from_live)
        except Exception as e:
            failed += 1
            for f in FILES:
                shutil.copy2(safe / f, folder / f)
            print(f"   {key} not updated: {type(e).__name__}: {str(e)[:200]}", flush=True)
        for extra in ("new_images.csv", "water_timeseries.png", "lake_composition.png", "yearly_summary.csv"):
            (folder / extra).unlink(missing_ok=True)
    for r in write_index(data, web)["lakes"]:
        print(f"{r['name']}: {r['now_ha']} ha on {r['date']}, usually {r['usual_ha']}")
    return 1 if failed == len(ORDER) else 0


if __name__ == "__main__":
    raise SystemExit(main())
