"""Find the lakes in the satellite water record and correct their frames.

    python scripts/find_lakes.py            # only if it hasn't been done
    python scripts/find_lakes.py --again

Writes outputs/lakes.json. Two or three small downloads. To name a lake that
was found, change its "name" there; it survives the next run.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from avlokan.places import FOUND, locate  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--places", default=str(FOUND))
    p.add_argument("--again", action="store_true")
    a = p.parse_args()
    if Path(a.places).exists() and not a.again:
        print("The lakes are already located.")
        return 0
    locate(a.places, log=lambda m: print(m, flush=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
