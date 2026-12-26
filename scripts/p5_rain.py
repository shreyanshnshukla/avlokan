"""Rain watch for India's landslide districts.

    python scripts/p5_rain.py

Writes outputs/mountains/rain.json. The first run also reads five past
monsoons per place to learn what is normal there.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="outputs")
    a = p.parse_args()
    from avlokan.landslide.rain import update

    r = update(Path(a.out) / "mountains", log=lambda m: print(m, flush=True))
    for x in r["places"]:
        print(f"{x['level_name']:8} {x['district']}, {x['state']}: {x['mm']:.0f} mm in {x['hours']} h "
              f"(warning from {x['warning_mm']:.0f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
