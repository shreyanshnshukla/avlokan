"""Phase 5: find fresh landslides in a hill area.

    python scripts/p5_landslide.py --place wayanad

Two comparisons, each between the same months of two years:

  test    before and after a disaster whose position is published. If the
          method can't find that one, its other findings shouldn't be believed.
  latest  the most recent clear months against the same months a year earlier.

Writes outputs/<place>/landslide/: slides.csv, slides.npz, summary.json, and
the pictures the panel shows. About 30 small downloads; stopping loses nothing.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

BANDS = ("B02", "B03", "B04", "B08", "B11")
WINDOW = 150
LATEST_WINDOW = 100


def shift_year(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 February
        return d.replace(year=d.year + n, day=28)


def picture(aoi, start: date, end: date, cache: Path, progress, scenes: int = 5):
    """A cloud-free picture of one period: (bands, first day, last day, images)."""
    from avlokan.data.composite import composite_from_files, fetch_scene, greenest, select_scenes
    from avlokan.data.stac import search_scenes

    chosen = select_scenes(search_scenes(aoi, start, end, max_cloud=60), aoi.bbox, scenes)
    if not chosen:
        return None
    paths = []
    for tiles in chosen:
        day = tiles[0].datetime.date()
        progress(day)
        paths.append(fetch_scene(tiles, aoi, cache / f"{day}.npz", BANDS + ("SCL",), log=lambda m: print(m, flush=True)))
    days = [t[0].datetime.date() for t in chosen]
    if len(paths) == 1:
        paths = paths * 2  # the median needs two looks; one image counts for both
    bands, _ = composite_from_files(paths, BANDS)
    bands["GREEN"] = greenest(paths)
    return bands, days[0], days[-1], len(days)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--place", required=True)
    p.add_argument("--out", default="outputs")
    p.add_argument("--today", default=str(date.today()))
    a = p.parse_args()

    from avlokan.config import DATA
    from avlokan.construction.landcover import YEARS, load_landcover
    from avlokan.flood.risk import load_dem, slope_deg
    from avlokan.geo import Grid, load_layers, save_layers
    from avlokan.landslide.detect import find_slides, follow, plant_loss, steep_above_homes
    from avlokan.landslide.places import EVENTS, HILLS
    from avlokan.panel.frames import save_frame, write_index
    from avlokan.places import km
    from avlokan.viz.maps import rgb_from_bands

    if a.place not in HILLS:
        p.error(f"no such hill area: {a.place}")
    aoi, event, today = HILLS[a.place], EVENTS.get(a.place), date.fromisoformat(a.today)
    out = Path(a.out) / a.place / "landslide"
    cache = out / "scenes"
    grid = Grid.for_aoi(aoi, DATA.crs, DATA.resolution_m)

    ground = out / "ground.npz"
    if ground.exists() and load_layers(ground)[0] != grid:
        # The frame was moved since: images cut to the old one don't fit.
        ground.unlink()
        shutil.rmtree(cache, ignore_errors=True)
    if not ground.exists():
        print("Reading the shape of the ground and where buildings are", flush=True)
        dem = load_dem(aoi, grid)
        built = load_landcover(aoi, grid, YEARS[-1]) == 7
        save_layers(ground, grid, dem=dem, built=built)
    _, g = load_layers(ground)
    dem, built = g["dem"], g["built"].astype(bool)
    slope = slope_deg(dem, grid.res)

    runs = []
    if event:
        d = date.fromisoformat(event.date) + timedelta(days=1)
        end = min(d + timedelta(days=WINDOW), today)
        runs.append(("test", (shift_year(d, -1), shift_year(end, -1)), (d, end)))
    start = today - timedelta(days=LATEST_WINDOW)
    runs.append(("latest", (shift_year(start, -1), shift_year(today, -1)), (start, today)))

    total, n, seen = 14 * (len(runs) - 1) + 10, 0, set()

    def progress(day):
        nonlocal n
        n += 1
        print(f"{min(n, total)}/{total}  satellite image {day}", flush=True)

    frames, rows, layers, summary = [], [], {}, {"place": a.place, "runs": {}}
    for name, before_w, after_w in runs:
        # A disaster season is a cloudy one, so the test looks at more images.
        looks = 7 if name == "test" else 5
        before, after = (picture(aoi, *w, cache, progress, looks) for w in (before_w, after_w))
        if before is None or after is None:
            print(f"{name}: no usable images in one of the two periods", flush=True)
            continue
        loss, drop, shift = plant_loss(before[0], after[0])
        slides, labels = follow(*find_slides(loss, drop, dem, slope, grid, built), loss, dem, grid, built)
        seen_share = float(np.isfinite(after[0]["B08"] + before[0]["B08"]).mean())
        info = {"before": [str(before[1]), str(before[2])], "after": [str(after[1]), str(after[2])],
                "images": [before[3], after[3]], "found": len(slides), "seen": round(seen_share, 3),
                "season_shift": round(shift, 3)}
        if name == "test":
            dist = [km(event.lat, event.lon, s["lat"], s["lon"]) for s in slides]
            r, c = np.nonzero(labels)
            if len(r):  # to the nearest pixel of any candidate, not just its top
                lon, lat = grid.pixel_to_lonlat(r, c)
                to = np.hypot((lat - event.lat) * 110.9, (lon - event.lon) * 111.3 * np.cos(np.radians(event.lat)))
                i = int(to.argmin())
                info |= {"nearest_km": round(float(to[i]), 2), "hit": int(labels[r[i], c[i]])}
            info |= {"event": event.name, "source": event.source, "passed": bool(info.get("nearest_km", 99) <= 0.25),
                     "tops_km": [round(x, 2) for x in dist[:5]]}
            print(f"Test on {event.name}: " + (f"found, {info['nearest_km'] * 1000:.0f} m from the published point"
                                               if info["passed"] else "NOT found"), flush=True)
        summary["runs"][name] = info
        rows += [s | {"run": name, "n": i, "before": info["before"][1], "after": info["after"][0], "after_last": info["after"][1]}
                 for i, s in enumerate(slides, 1)]
        layers[f"{name}_slides"] = labels.astype("int16")
        for part in (before, after):
            day = str(part[2])
            if day not in seen:
                seen.add(day)
                rgb = (rgb_from_bands(part[0], 3.5) * 255).astype("uint8")
                mark = None
                if part is after:
                    edge = labels > 0
                    mark = np.zeros((*edge.shape, 4), "uint8")
                    mark[edge] = (200, 55, 45, 190)
                frames.append(save_frame(out / "pictures", day, rgb, grid, mark))
    if not summary["runs"]:
        print("No usable images. Try again in a few weeks.")
        return 1
    write_index(out / "pictures", frames)
    layers["steep_above_homes"] = steep_above_homes(dem, slope, built, grid)
    save_layers(out / "slides.npz", grid, **layers)
    ways = {f"{r['run']}-{r['n']}": r.pop("way") for r in rows}
    (out / "ways.json").write_text(json.dumps(ways), encoding="utf-8")
    cols = ["run", "n", "area_ha", "fall_m", "length_m", "slope_deg", "drop", "evidence", "lat", "lon", "foot_lat", "foot_lon",
            "built_near_ha", "to_built_m", "debris_ha", "run_m", "path_built_ha", "first_built_m", "before", "after", "after_last"]
    pd.DataFrame(rows, columns=cols).to_csv(out / "slides.csv", index=False)
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"{len([r for r in rows if r['run'] == 'latest'])} fresh candidates to check")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
