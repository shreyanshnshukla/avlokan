"""Survey one more lake from the start, for the public Lakes page.

    python scripts/add_lake.py --key pichola --name "Lake Pichola" --city Udaipur --lat 24.572 --lon 73.678

Give any point in the water. The frame and outline come from the JRC water
record, then every Sentinel-2 image since 2017 is measured. Writes lakes/<key>/
and one picture a year, from about the same date, to web/lakes/<key>/.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from avlokan.config import AOI, DATA  # noqa: E402
from avlokan.geo import Grid  # noqa: E402
from avlokan.lakes_page import clear_rows, publish_picture  # noqa: E402


def yearly_dates(ts: pd.DataFrame, month: int = 12, day: int = 1, reach: int = 45) -> list:
    """For each year the clear image nearest one calendar day, and the newest."""
    ok = clear_rows(ts)
    ok = ok[ok["valid_fraction"] >= 0.97]
    out = []
    for y in sorted(ok["date"].dt.year.unique()):
        off = (ok["date"] - pd.Timestamp(int(y), month, day)).abs()
        if off.min() <= pd.Timedelta(days=reach):
            out.append(ok.loc[off.idxmin(), "date"].date())
    return sorted({*out, ok["date"].max().date()})


def main() -> int:
    p = argparse.ArgumentParser()
    for a in ("key", "name", "city"):
        p.add_argument("--" + a, required=True)
    p.add_argument("--lat", type=float, required=True)
    p.add_argument("--lon", type=float, required=True)
    p.add_argument("--reach-km", type=float, default=7)
    p.add_argument("--start", default="2017-01-01")
    a = p.parse_args()

    from avlokan.data.stac import dedupe_by_day, fresh_stack, load_jrc_occurrence, search_scenes
    from avlokan.panel.frames import save_frame
    from avlokan.places import find_lakes, framed, lake_at
    from avlokan.processing.lake import boundary_from_jrc
    from avlokan.survey import update_lake
    from avlokan.viz.plots import rgb

    wide = AOI(key=a.key, name=a.name, lat=a.lat, lon=a.lon, pad_deg=a.reach_km / 111)
    grid = Grid.for_aoi(wide, DATA.crs, DATA.resolution_m)
    mine = lake_at(boundary_from_jrc(load_jrc_occurrence(wide, grid)), grid, a.lat, a.lon)
    found = find_lakes(mine, grid)[0]
    if found["cut"]:
        print("The lake runs out of the frame: use a larger --reach-km")
        return 1
    aoi = framed(wide, found)
    print(a.name, found, aoi.bbox, flush=True)
    update_lake(aoi, ROOT / "lakes", a.start, str(date.today()), workers=8, log=lambda m: print(m, flush=True))
    folder = ROOT / "lakes" / a.key
    report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
    (folder / "report.json").write_text(json.dumps(report | {"city": a.city, "seed": [found["lat"], found["lon"]]}, indent=2), encoding="utf-8")
    for f in folder.iterdir():
        if f.name not in ("water_timeseries.csv", "report.json", "outline.npz"):
            f.unlink()
    ts = pd.read_csv(folder / "water_timeseries.csv", parse_dates=["date"])
    for d in yearly_dates(ts):
        for _ in range(3):
            try:
                items = [i for i in dedupe_by_day(search_scenes(aoi, d, d + timedelta(days=1), max_cloud=101)) if i.datetime.date() == d]
                scene = fresh_stack(items, aoi).isel(time=0).load()
                with tempfile.TemporaryDirectory() as t:
                    pic = save_frame(Path(t), str(d), (rgb(scene) * 255).astype(np.uint8), Grid.for_aoi(aoi, DATA.crs, DATA.resolution_m))
                    publish_picture(Path(t) / pic["rgb"], ROOT / "web" / "lakes" / a.key / f"{d}.jpg")
                print("picture", d, flush=True)
                break
            except Exception as e:
                print("picture", d, "failed:", repr(e)[:200], flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
