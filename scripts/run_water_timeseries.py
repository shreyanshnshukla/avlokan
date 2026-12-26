"""Phase 1 CLI: water-area history for one or all Indore lakes.

Examples
    python scripts/run_water_timeseries.py --lake sirpur
    python scripts/run_water_timeseries.py --lake all --start 2019-01-01
    python scripts/run_water_timeseries.py --lake bilawali --method otsu
    python scripts/run_water_timeseries.py --lake pipliyapala --show-bbox
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from avlokan.places import FOUND, lakes  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description="Avlokan Phase 1: lake water-area time series")
    p.add_argument("--lake", default="sirpur", help="a lake's key, or 'all'")
    p.add_argument("--start", default="2017-01-01")
    p.add_argument("--end", default=str(date.today()))
    p.add_argument("--index", choices=["mndwi", "ndwi"], default="mndwi")
    p.add_argument("--method", choices=["fixed", "otsu", "lake"], default="lake",
                   help="lake (default) = strict 0.0 outside the lake; inside it, index > -0.15 or classifier says water, never vegetation. Falls back to fixed without the JRC boundary.")
    p.add_argument("--threshold", type=float, default=0.0)
    p.add_argument("--out", default="outputs_lake")
    p.add_argument("--no-jrc", action="store_true",
                   help="don't use the JRC lake boundary; build it from this run's own history")
    p.add_argument("--show-bbox", action="store_true", help="print the AOI box as GeoJSON and exit")
    p.add_argument("--places", default=str(FOUND), help="where find_lakes.py put the lakes")
    a = p.parse_args()
    LAKES = lakes(a.places)

    keys = list(LAKES) if a.lake == "all" else [a.lake]
    unknown = [k for k in keys if k not in LAKES]
    if unknown:
        p.error(f"unknown lake(s): {unknown}")

    if a.show_bbox:
        for k in keys:
            x0, y0, x1, y1 = LAKES[k].bbox
            geo = {"type": "Feature", "properties": {"name": LAKES[k].name},
                   "geometry": {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}}
            print(json.dumps(geo))
        return 0

    from avlokan.pipeline import run_lake
    from avlokan.survey import NoLakeHere, update_lake

    for k in keys:
        if a.method == "lake" and a.index == "mndwi" and a.threshold == 0 and not a.no_jrc:
            # The normal route: keeps what is already measured, fetches the rest.
            try:
                r = update_lake(LAKES[k], a.out, a.start, a.end, log=lambda m: print(m, flush=True))
            except NoLakeHere as e:
                print(e)
                return 1
            print(f"{r['name']}: {r['scenes_usable']} clear images, {r['first_date']} to {r['last_date']}")
            continue
        report = run_lake(LAKES[k], a.start, a.end, a.out, use_jrc=not a.no_jrc,
                          index=a.index, method=a.method, threshold=a.threshold)
        print(json.dumps(report, indent=2))
        if not LAKES[k].verified:
            print(f"Note: the {LAKES[k].name} bbox hasn't been verified on a map yet (see avlokan/config.py).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
