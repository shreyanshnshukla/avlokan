"""One satellite picture per season for the panel's timeline.

    python scripts/lake_timeline.py --lake sirpur

Uses the dates an earlier run already judged clear: for each year, the image
closest to that season's typical open water, after the monsoon and before it.
About 20 small downloads. Pictures already saved are skipped.
"""

from __future__ import annotations

import argparse
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from avlokan.config import DATA  # noqa: E402
from avlokan.places import FOUND, lakes  # noqa: E402


def typical_dates(ts, seasons=("pre_monsoon", "post_monsoon")):
    ok = ts[ts["usable"] & ts["season"].isin(seasons)]
    out = []
    for _, g in ok.groupby(["year", "season"]):
        # Clear over the whole picture first (it's going to be looked at), then typical.
        g = g[g["valid_fraction"] >= max(0.97, g["valid_fraction"].max() - 0.01)] if (
            g["valid_fraction"].max() >= 0.97) else g.nlargest(1, "valid_fraction")
        out.append(g.loc[(g["open_water_ha"] - g["open_water_ha"].median()).abs().idxmin(), "date"])
    clear = ts[ts["usable"] & (ts["valid_fraction"] >= 0.97)]
    if len(clear):
        out.append(clear["date"].max())  # and the latest one, whatever the season
    return sorted(set(out))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--lake", default="sirpur")
    p.add_argument("--places", default=str(FOUND))
    p.add_argument("--outputs", nargs="*", default=[str(ROOT / "outputs_lake"), str(ROOT / "outputs")])
    a = p.parse_args()
    LAKES = lakes(a.places)
    if a.lake not in LAKES:
        p.error(f"no such lake: {a.lake}")

    from avlokan.analysis.timeseries import scene_water
    from avlokan.data.stac import dedupe_by_day, fresh_stack, search_scenes
    from avlokan.geo import Grid
    from avlokan.panel.frames import class_overlay, read_index, save_frame, write_index
    from avlokan.panel.server import lake_folder, read_series
    from avlokan.survey import lake_outline
    from avlokan.viz.plots import rgb

    aoi = LAKES[a.lake]
    folder = lake_folder([Path(o) for o in a.outputs], a.lake)
    if folder is None:
        print(f"Run scripts/run_water_timeseries.py --lake {a.lake} first.")
        return 1
    dates = typical_dates(read_series(folder / "water_timeseries.csv"))
    out = folder / "timeline"
    # Frames without detected classes came from the before/after figure; redo those.
    wanted = {str(d.date()) for d in dates}
    frames = [f for f in read_index(out) if f.get("classes") and f["date"] in wanted]
    have = {f["date"] for f in frames}
    boundary, failed = None, 0
    grid = Grid.for_aoi(aoi, DATA.crs, DATA.resolution_m)
    for i, d in enumerate(dates, 1):
        day = d.date()
        if str(day) in have:
            continue
        print(f"{i}/{len(dates)}  {day}", flush=True)
        try:
            if boundary is None:
                boundary = lake_outline(aoi, folder, grid)
            items = [it for it in dedupe_by_day(search_scenes(aoi, day, day + timedelta(days=1), max_cloud=101))
                     if it.datetime.date() == day]
            scene = fresh_stack(items, aoi).isel(time=0).load()
        except Exception as e:  # one bad download shouldn't lose the rest
            print(f"   skipped: {type(e).__name__}: {e}")
            failed += 1
            continue
        w = scene_water(scene, method="lake", boundary=boundary)
        picture = (rgb(scene) * 255).astype(np.uint8)
        frames.append(save_frame(out, str(day), picture, grid,
                                 class_overlay(w["mask"], w["veg"], boundary, w["clear"])))
        write_index(out, frames)
    print(f"{len(frames)} pictures ready." + (f" {failed} failed; run again to retry." if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
