"""Make a read-only copy of the panel that any web host can serve.

    python scripts/export_site.py            # writes site/
    python scripts/export_site.py --out docs/demo

Names and notes from the review log are left out.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=str(ROOT / "site"))
    p.add_argument("--outputs", nargs="*", default=[str(ROOT / "outputs_lake"), str(ROOT / "outputs")])
    p.add_argument("--plain", action="store_true", help="no online background map")
    a = p.parse_args()
    from avlokan.panel.export import export

    out = Path(a.out).resolve()
    if out.exists() and not (out / "data.js").exists():
        print(f"{out} already has something else in it. Choose another folder.")
        return 1
    try:
        r = export([Path(o) for o in a.outputs], out, a.plain)
    except RuntimeError as e:
        print(e)
        return 1
    print(f"{', '.join(r['places'])}: {r['pictures']} pictures. Open {out / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
