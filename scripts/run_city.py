"""City-wide results in one command, safe to stop and rerun.

    python scripts/run_city.py                       # Indore, quick route
    python scripts/run_city.py --flood-years 2019-2026
    python scripts/run_city.py --composites 2024,2026

1. New construction 2017-2023 from published land cover (small downloads)
2. Flags where it falls inside water-body buffers and your own zones
3. Flood history from radar, and a flood risk map
Then open the panel: python scripts/panel.py
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def step(title: str, *args: str) -> bool:
    print(f"\n== {title}", flush=True)
    t0 = time.time()
    code = subprocess.run([sys.executable, str(HERE / args[0]), *args[1:]], cwd=HERE.parent).returncode
    print(f"== {'done' if code == 0 else 'FAILED'} in {(time.time() - t0) / 60:.1f} min", flush=True)
    return code == 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--area", default="indore")
    p.add_argument("--flood-years", default="2023-2026")
    p.add_argument("--composites", help="also build cloud-free images for these years, e.g. 2024,2026")
    p.add_argument("--skip-flood", action="store_true")
    a = p.parse_args()
    results = {}
    results["construction"] = step("New construction, 2017-2023", "p2_detect_change.py", "--area", a.area,
                                   "--method", "landcover")
    if results["construction"]:
        zones = HERE.parent / "zones" / f"{a.area}_zones.geojson"
        extra = ["--zones", str(zones)] if zones.exists() else []
        results["encroachment"] = step("Construction near water", "p3_flag_encroachment.py", "--area", a.area, *extra)
    if not a.skip_flood:
        results["flood"] = step("Flood history from radar", "p4_flood.py", "--area", a.area, "--years", a.flood_years)
    if a.composites:
        results["images"] = step("Cloud-free images", "build_composites.py", "--area", a.area, "--years", a.composites)
    print("\n" + "\n".join(f"{'ok    ' if ok else 'FAILED'}  {name}" for name, ok in results.items()))
    if not all(results.values()):
        print("Rerun the same command to pick up where it stopped.")
        return 1
    print("Open the panel: python scripts/panel.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
