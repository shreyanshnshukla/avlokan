"""The public page about the lakes: how full each is, against its own past.

Every number is the open water inside the lake's fixed outline. "Usual" is what
the same lake held around the same day in earlier years, because a lake that is
half full in May is normal and in December is not.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

SEED = Path(__file__).resolve().parents[1] / "lakes"
PLACES = json.loads((SEED / "places.json").read_text(encoding="utf-8"))
ORDER = tuple(k for c in PLACES["cities"] for k in c["lakes"])
SHOWN = 640         # pixels on the short side of a published picture
BRIGHTER = 1.5      # the same for every date, so dates stay comparable


def clear_rows(ts: pd.DataFrame) -> pd.DataFrame:
    return ts[ts["usable"].astype(str).str.lower().eq("true")].sort_values("date")


def usual(ok: pd.DataFrame, day: pd.Timestamp, window: int = 20) -> tuple[float, int] | None:
    """Middle of earlier years' values within `window` days of this calendar day."""
    by_year = []
    for y in range(int(ok["date"].dt.year.min()), day.year):
        near = ok[(ok["date"] - day.replace(year=y, day=min(day.day, 28))).abs() <= pd.Timedelta(days=window)]
        if len(near):
            by_year.append(float(near["open_water_ha"].median()))
    return (float(np.median(by_year)), len(by_year)) if len(by_year) >= 4 else None


def describe(ts: pd.DataFrame, report: dict) -> dict:
    ok = clear_rows(ts)
    last = ok["date"].max()
    recent = ok[ok["date"] >= last - pd.Timedelta(days=15)].tail(3)      # one image can be hazy; three rarely are
    now, was = float(recent["open_water_ha"].median()), usual(ok, last)
    after = ok[ok["season"] == "post_monsoon"].groupby("year")["open_water_ha"].median()
    return {"key": report["aoi"], "name": report["name"].split(" (")[0], "outline_ha": round(report["lake_boundary_ha"], 1),
            "date": str(last.date()), "now_ha": round(now, 1), "usual_ha": was and round(was[0], 1), "usual_years": was and was[1],
            "share": was and round(now / was[0], 3), "images": int(len(ok)),
            "after_monsoon": {int(y): round(float(v), 1) for y, v in after.items()},
            "points": [[str(d.date()), round(float(v), 1)] for d, v in zip(ok["date"], ok["open_water_ha"])]}


def read(folder: Path) -> dict:
    return describe(pd.read_csv(folder / "water_timeseries.csv", parse_dates=["date"]),
                    json.loads((folder / "report.json").read_text(encoding="utf-8")))


def write_index(data: Path, web: Path) -> dict:
    """data: _site/data/lakes. web: the folder with a picture for each year."""
    rows = []
    for c in PLACES["cities"]:
        for key in c["lakes"]:
            row = read(data / key)
            pics = {p.stem: f"lakes/{key}/{p.name}" for p in (web / key).glob("*.jpg")}
            pics |= {p.stem: f"data/lakes/{key}/{p.name}" for p in (data / key).glob("*.jpg")}
            rows.append(row | {"name": PLACES["names"].get(key, row["name"]), "city": c["city"], "story": PLACES["stories"].get(key),
                               "pictures": [{"date": d, "src": pics[d]} for d in sorted(pics)]})
    out = {"lakes": rows, "rain": {c["city"]: {k: c[k] for k in ("months", "typical_mm", "mm")} for c in PLACES["cities"]}}
    (data / "index.json").write_text(json.dumps(out), encoding="utf-8")
    return out


def publish_picture(png: Path, jpg: Path) -> None:
    """Trim the panel picture's see-through tilted edge, take out haze (each
    colour's darkest hundredth becomes black) and save it for the web."""
    from PIL import Image

    im = Image.open(png).convert("RGBA")
    x = np.asarray(im)
    h, w = x.shape[:2]
    cut = max(3, round(0.022 * max(w, h)))
    while cut < min(w, h) // 5 and min(e.min() for e in (x[cut, cut:-cut, 3], x[-cut - 1, cut:-cut, 3], x[cut:-cut, cut, 3], x[cut:-cut, -cut - 1, 3])) < 255:
        cut += 1
    rgb = x[cut:h - cut, cut:w - cut, :3].astype("float32")
    dark = np.maximum(np.percentile(rgb, 1, axis=(0, 1)) - 6, 0)
    rgb = (rgb - dark) * (255 / (255 - dark))
    rgb = 255 * (np.clip(rgb, 0, 255) / 255) ** (1 / BRIGHTER)
    rgb *= min(1.6, max(0.8, 92 / max(float(np.median(rgb)), 1)))          # hazy and clear days end up equally bright
    im = Image.fromarray(np.clip(rgb, 0, 255).astype("uint8"))
    k = max(1.0, SHOWN / min(im.size))
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    im.thumbnail((820, 820), Image.LANCZOS)
    jpg.parent.mkdir(parents=True, exist_ok=True)
    im.save(jpg, quality=76, progressive=True, optimize=True)
