"""Cut the 3D landscapes for the public site out of a finished landslide run.

    python scripts/build_3d.py --place wayanad

Needs outputs/<place>/landslide/ from scripts/p5_landslide.py. Writes to
web/3d/<place>/: height.bin (metres above the lowest point, unsigned 16 bit, row
by row from the north-west), before.jpg, after.jpg, slide.png and about.json. Only the
published disaster is exported, never an unconfirmed find.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

SPAN_M = 6800          # side of the square shown
MESH = 341             # height points along a side: 20 m apart
MIDDLE = 0.33          # brightness of the middle pixel, 0 to 1
PICTURE = 1360         # pixels along a side, twice the satellite's own detail


def square(event_way, shape, res):
    """The square around the debris path, kept inside the frame."""
    n = min(int(SPAN_M / res), *shape)
    r, c = (int(np.mean([w[i] for w in event_way])) for i in (0, 1))
    r0 = int(np.clip(r - n // 2, 0, shape[0] - n))
    c0 = int(np.clip(c - n // 2, 0, shape[1] - n))
    return r0, c0, n


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--place", required=True)
    p.add_argument("--outputs", default="outputs")
    p.add_argument("--web", default="web/3d")
    a = p.parse_args()

    from datetime import date

    from PIL import Image
    from scipy import ndimage

    from avlokan.data.composite import composite_from_files, greenest
    from avlokan.flood.risk import slope_deg
    from avlokan.geo import load_layers
    from avlokan.landslide.detect import downstream, find_slides, follow, path_down, plant_loss
    from avlokan.landslide.places import EVENTS

    src = Path(a.outputs) / a.place / "landslide"
    event = EVENTS[a.place]
    grid, g = load_layers(src / "ground.npz")
    dem, built = g["dem"], g["built"].astype(bool)
    run = json.loads((src / "summary.json").read_text(encoding="utf-8"))["runs"]["test"]

    def period(first, last):
        files = [f for f in sorted((src / "scenes").glob("*.npz")) if first <= f.stem <= last]
        bands, _ = composite_from_files(files, ("B02", "B03", "B04", "B08", "B11"))
        bands["GREEN"] = greenest(files)
        return bands, files

    def clearest(files):
        """One day's picture looks better than a blend, if one day was clear."""
        def clear(f):
            with np.load(f) as z:
                scl, blue = z["SCL"], z["B02"]
                return float(np.isin(scl, (4, 5, 6, 7)).mean()) - float((blue > 2600).mean())
        best = max(files, key=clear)
        with np.load(best) as z:
            shift = 1000.0 if float(z["__baseline__"]) >= 4 else 0.0
            return {k: (z[k].astype("float32") - shift) / 10000 for k in ("B02", "B03", "B04")}, best.stem

    (before, nb), (after, na) = period(*run["before"]), period(*run["after"])
    loss, drop, _ = plant_loss(before, after)
    slides, labels = follow(*find_slides(loss, drop, dem, slope_deg(dem, grid.res), grid, built), loss, dem, grid, built)
    rr, cc = np.nonzero(labels)
    lon, lat = grid.pixel_to_lonlat(rr, cc)
    i = int(np.hypot(lat - event.lat, (lon - event.lon) * np.cos(np.radians(event.lat))).argmin())
    hit = int(labels[rr[i], cc[i]])
    s = slides[hit - 1]
    on = labels == hit

    r0, c0, n = square(np.argwhere(on)[::50], dem.shape, grid.res)
    cut = np.s_[r0:r0 + n, c0:c0 + n]
    h = np.nan_to_num(dem[cut], nan=float(np.nanmin(dem[cut])))
    low = float(h.min())
    mesh = np.asarray(Image.fromarray(h.astype("float32")).resize((MESH, MESH), Image.BILINEAR))

    out = Path(a.web) / a.place
    out.mkdir(parents=True, exist_ok=True)
    np.round((mesh - low) * 10).clip(0, 65535).astype("<u2").tofile(out / "height.bin")   # tenths of a metre

    def picture(b, name):
        rgb = np.dstack([b[k][cut] for k in ("B04", "B03", "B02")])
        lo, hi = (np.nanpercentile(rgb, 0.5, axis=(0, 1)), np.nanpercentile(rgb, 99.3, axis=(0, 1)).max())
        x = np.clip((np.nan_to_num(rgb, nan=float(np.nanmedian(rgb))) - lo * 0.8) / (hi - lo.min() * 0.8), 0, 1) ** 0.62
        x = np.clip(x * MIDDLE / float(np.median(x)), 0, 1)
        img = Image.fromarray((x * 255).astype("uint8")).resize((PICTURE, PICTURE), Image.LANCZOS)
        img.save(out / name, quality=84, progressive=True)

    (was, day0), (now, day1) = clearest(nb), clearest(na)
    # Season and sun differ between the two days; the same middle brightness for
    # both leaves only the ground to compare.
    picture(now, "after.jpg")
    picture(was, "before.jpg")
    soft = np.asarray(Image.fromarray((on[cut] * 255).astype("uint8")).resize((PICTURE // 2,) * 2, Image.BICUBIC))
    Image.fromarray(soft).save(out / "slide.png")

    # The way down from the top of the scar, as far as debris lies beside it.
    top = np.unravel_index(np.where(on, dem, -np.inf).argmax(), on.shape)
    line = path_down(downstream(dem), (int(top[0]), int(top[1])), on.shape[1], grid.res)
    near = ndimage.binary_dilation(on, iterations=8)[line[:, 0], line[:, 1]]
    line = line[:int(np.nonzero(near)[0][-1]) + 1]
    # Measured along every 25th point: pixel by pixel the staircase adds a fifth.
    run_m = float(np.hypot(*np.diff(np.r_[line[:-1:25], line[-1:]], axis=0).T).sum()) * grid.res
    way = [[round((int(c) - c0) / n, 4), round((int(r) - r0) / n, 4)] for r, c in line[::6]]
    about = {"place": a.place, "event": event.name, "date": event.date, "source": event.source, "lat": s["lat"], "lon": s["lon"],
             "span_m": round(n * grid.res), "mesh": MESH, "low_m": round(low), "high_m": round(float(h.max())),
             "area_ha": round(s["area_ha"] + s["debris_ha"], 1), "run_m": round(run_m, -2), "drop_m": round(float(dem[top] - dem[tuple(line[-1])]), -1),
             "before": day0, "after": day1, "images": [len(nb), len(na)], "way": way, "made": str(date.today())}
    (out / "about.json").write_text(json.dumps(about, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in about.items() if k != "way"}, indent=1), len(way), "points on the path")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
