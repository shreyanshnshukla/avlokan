"""Build the public website into _site/, and read the day's data into it.

    python scripts/build_site.py                 pages, 3D models and today's data
    python scripts/build_site.py --offline       pages only, keeping _site/data
    python scripts/build_site.py --serve         and open it on this computer

GitHub runs this every few hours (.github/workflows/site.yml). The public site
is separate from the admin panel: it never contains unconfirmed finds, review
notes or office addresses.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WEB = ROOT / "web"
LIVE = "https://shreyanshnshukla.github.io/avlokan/"
MENU = [("index.html", "Today"), ("explore.html", "3D map"), ("lakes.html", "Lakes"), ("photo.html", "Check a photo"), ("ready.html", "Be ready"),
        ("about.html", "How it works")]

LAYOUT = """<!doctype html>
<html lang="en-IN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{about}">
<meta property="og:title" content="{title}"><meta property="og:description" content="{about}"><meta property="og:type" content="website">
<meta property="og:url" content="{url}"><meta property="og:image" content="{live}img/share.jpg"><meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#f3f7f1">
<link rel="icon" href="img/icon.svg" type="image/svg+xml"><link rel="manifest" href="site.webmanifest">
<link rel="preload" href="fonts/anek-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="css/site.css?{version}">
</head>
<body>
<a class="skip" href="#main">Skip to the page</a>
<header class="top"><div class="wrap">
<a class="brand" href="index.html">Avlokan <span lang="hi">अवलोकन</span></a>
<nav aria-label="Pages">{menu}</nav>
<a class="sos" href="tel:112">Emergency: 112</a>
</div></header>
<main id="main">
{body}
</main>
<footer class="foot"><div class="wrap">
<div><p><b>Avlokan</b></p><p>A student project by Shreyansh Nandan Shukla, VIT Bhopal. It isn't a government service. Follow your district administration first.</p>
<p><a href="https://github.com/shreyanshnshukla/avlokan">Code on GitHub</a></p></div>
<dl><dt><a href="tel:112">112</a></dt><dd>Any emergency</dd><dt><a href="tel:1070">1070</a></dt><dd>State disaster control room</dd><dt><a href="tel:1077">1077</a></dt><dd>District disaster control room</dd></dl>
<div><p>Satellite pictures: contains modified Copernicus Sentinel data. Any-place picture: <a href="https://s2maps.eu">Sentinel-2 cloudless</a> by EOX IT Services GmbH. Weather: <a href="https://open-meteo.com">Open-Meteo</a>.</p></div>
</div></footer>
{script}
</body>
</html>
"""


def photo_facts() -> dict[str, str]:
    """What the pages say about the photo check comes from its own test, not from hand-typed numbers."""
    head = WEB / "photo" / "head.json"
    if not head.exists():
        return {"PHOTO_RESULT": "Still being trained", "PHOTO_TRAINING": "The photo check is still being trained. Come back soon."}
    t = json.loads(head.read_text(encoding="utf-8"))["test"]
    return {"PHOTO_RESULT": t["result"], "PHOTO_TRAINING": t["training"]}


def page(path: Path, version: str) -> str:
    text = path.read_text(encoding="utf-8")
    for k, v in photo_facts().items():
        text = text.replace(k, v)
    meta = dict(re.findall(r"<!-- (title|about|script): (.*?) -->\n", text))
    body = re.sub(r"<!-- (?:title|about|script): .*? -->\n", "", text)
    menu = "".join(f'<a href="{f}"{" aria-current=page" if f == path.name else ""}>{t}</a>' for f, t in MENU)
    script = f'<script type="module" src="js/{meta["script"]}?{version}"></script>' if "script" in meta else '<script type="module" src="js/common.js"></script>'
    return LAYOUT.format(title=html.escape(meta["title"]), about=html.escape(meta["about"], quote=True), menu=menu, body=body, script=script,
                         version=version, live=LIVE, url=LIVE + ("" if path.name == "index.html" else path.name))


def build(out: Path) -> str:
    files = [f for f in sorted(WEB.rglob("*")) if f.is_file() and f.parent.name != "pages"]
    version = hashlib.sha256(b"".join(f.read_bytes() for f in files + sorted((WEB / "pages").glob("*.html")))).hexdigest()[:10]
    keep = out / "data"
    for old in out.glob("*") if out.exists() else []:
        if old != keep:
            shutil.rmtree(old) if old.is_dir() else old.unlink()
    for f in files:
        to = out / f.relative_to(WEB)
        to.parent.mkdir(parents=True, exist_ok=True)
        if f.suffix == ".js" and f.parent.name == "js":   # a new version is never mixed with old cached parts
            to.write_text(re.sub(r'(["\'])((?:\./|\.\./vendor/)[\w/]+\.js)\1', rf'\1\2?{version}\1', f.read_text(encoding="utf-8")), encoding="utf-8")
        else:
            shutil.copy2(f, to)
    for f in (WEB / "pages").glob("*.html"):
        (out / f.name).write_text(page(f, version), encoding="utf-8")
    sw = out / "sw.js"
    sw.write_text(sw.read_text(encoding="utf-8").replace("VERSION", version), encoding="utf-8")
    (out / ".nojekyll").touch()
    return version


def last_run(name: str):
    """What the live site has now, so a source that is down today keeps its last reading."""
    import requests

    try:
        r = requests.get(f"{LIVE}data/{name}", timeout=20)
        return r.json() if r.ok else {}
    except (requests.RequestException, ValueError):
        return {}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", default=str(ROOT / "_site"))
    p.add_argument("--offline", action="store_true")
    p.add_argument("--serve", type=int, nargs="?", const=8020)
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    print("Pages built, version", build(out))
    data = out / "data"
    if not a.offline:
        from avlokan.daily import collect

        data.mkdir(exist_ok=True)
        levels = last_run("rain_levels.json")
        if not levels.get("levels"):
            levels = json.loads((ROOT / "zones" / "rain_levels.json").read_text(encoding="utf-8"))
        (data / "rain_levels.json").write_text(json.dumps(levels), encoding="utf-8")
        got = collect(data, previous=last_run("today.json") | {"history": last_run("history.json")})
        lists = got["warnings"].get("list", [])
        if lists and not any(w["severity"] for w in lists):      # the details could not be read: keep one to see why
            from avlokan.daily import fetch

            try:
                (data / "cap.txt").write_bytes(fetch(lists[0]["link"])[:20000])
            except Exception as e:
                (data / "cap.txt").write_text(repr(e))
        print({k: v["ok"] for k, v in got.items() if isinstance(v, dict)}, len(got["warnings"].get("list", [])), "warnings,",
              len(got["news"].get("list", [])), "headlines")
    if a.serve:
        import functools
        import http.server

        print(f"http://localhost:{a.serve}")
        http.server.ThreadingHTTPServer(("127.0.0.1", a.serve), functools.partial(http.server.SimpleHTTPRequestHandler, directory=out)).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
