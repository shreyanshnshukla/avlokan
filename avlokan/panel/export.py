"""A read-only copy of the panel as plain files, for showing to people.

Same page, same data, no server. It leaves out who reviewed what: names and
notes are for the team, not the public.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from .server import STATIC, create_app

ABOUT = ("Avlokan watches Indore's lakes and city growth from space. Swipe between dated satellite pictures, read nine "
         "years of a lake as one stripe per clear satellite image, see what the alert rules would have caught, and "
         "look at the outlook for next summer. A map on the left, findings on the right.")


def export(roots: list[Path], out: Path, plain: bool = False) -> dict:
    """Write the copy to `out`. plain=True leaves out the online background
    map, for hosts that don't allow pictures from other sites."""
    import tempfile

    if out.exists():
        shutil.rmtree(out)
    (out / "static").mkdir(parents=True)
    answers, n = {}, 0
    with tempfile.TemporaryDirectory() as tmp:
        # An empty decision log: whatever was decided stays private.
        app = create_app(roots, Path(tmp) / "empty.db", Path(tmp) / "cache")
        c = TestClient(app, base_url="http://localhost")

        def get(path):
            r = c.get(path)
            r.raise_for_status()
            answers[path] = r.json()
            return answers[path]

        sites = get("/api/sites")
        for s in sites:
            s["open"] = 0
            if not s["ready"]:
                continue
            d = get(f"/api/sites/{s['key']}")
            for a in d["alerts"]:
                get(f"/api/alerts/{a['id']}")
            names = [f[k] for f in d["frames"] for k in ("rgb", "classes") if f.get(k)] + [x["file"] for x in d["layers"]]
            for name in names:
                target = out / "files" / s["key"] / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(c.get(f"/files/{s['key']}/{name}").content)
                n += 1
    if not any(s["ready"] for s in sites):
        shutil.rmtree(out)
        raise RuntimeError("Nothing has been surveyed yet, so there is nothing to show.")
    for name in ("panel.css", "panel.js", "vendor", "fonts"):
        src = STATIC / name
        (shutil.copytree if src.is_dir() else shutil.copy)(src, out / "static" / name)
    data = json.dumps({"plain": plain, "answers": answers}, ensure_ascii=False, separators=(",", ":"))
    (out / "data.js").write_text(f"window.AVLOKAN = {data};\n", encoding="utf-8")
    page = (STATIC / "index.html").read_text(encoding="utf-8").replace('"/static/', '"static/')
    page = page.replace("</title>", f'</title>\n<meta name="claude:search" content="{ABOUT}">\n<meta name="description" content="{ABOUT}">')
    page = re.sub(r'(<script src="static/vendor/leaflet.js">)', r'<script src="data.js"></script>\n\1', page)
    (out / "index.html").write_text(page, encoding="utf-8")
    return {"places": [s["name"] for s in sites if s["ready"]], "pictures": n}
