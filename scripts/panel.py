"""Open the Avlokan panel in your browser.

    python scripts/panel.py                 # stops when this window closes
    python scripts/panel.py --background    # keeps running; close it from the page

Reads whatever the other scripts have written to outputs/ and outputs_lake/.
Decisions are kept in outputs/panel/decisions.db.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def version() -> str:
    """Changes whenever an update changes the code."""
    return str(max(f.stat().st_mtime_ns for d in ("avlokan", "scripts") for f in (ROOT / d).rglob("*")
                   if f.suffix in (".py", ".js", ".css", ".html")))


def ask(port: int, path: str, body: dict | None = None) -> dict | None:
    """The answer from a panel already running on this port, or None."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", None if body is None else json.dumps(body).encode(),
                                 {"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def replace_old(port: int) -> bool:
    """True if a running panel should simply be shown. One from before an
    update is closed first, unless it is in the middle of a survey."""
    about = ask(port, "/api/about")
    if about is None:
        return False
    if about["version"] == version():
        print("Avlokan is already running. Opening it.")
        return True
    if about["surveying"]:
        print("A survey is running, so the update waits until you next start Avlokan. Opening the panel.")
        return True
    ask(port, "/api/quit", {})
    for _ in range(40):
        if ask(port, "/api/about") is None:
            return False
        time.sleep(0.25)
    return True


def background(a) -> int:
    log = Path(a.outputs[-1]) / "panel" / "panel.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    # A process of its own, so closing the starting window doesn't end it.
    own = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
           if os.name == "nt" else {"start_new_session": True})
    with log.open("w", encoding="utf-8") as f:
        p = subprocess.Popen([sys.executable, "-u", str(Path(__file__).resolve()), "--port", str(a.port), "--no-browser",
                              "--outputs", *a.outputs], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=f,
                             stderr=subprocess.STDOUT, env=os.environ | {"PYTHONUTF8": "1"}, **own)
    for _ in range(240):  # the first start compiles the libraries and can be slow
        if ask(a.port, "/api/about"):
            return 0
        if p.poll() is not None:
            break
        time.sleep(0.25)
    print("Avlokan could not start:\n" + log.read_text(encoding="utf-8", errors="replace")[-3000:])
    return 1


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8017)
    p.add_argument("--outputs", nargs="*", default=[str(ROOT / "outputs_lake"), str(ROOT / "outputs")])
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--background", action="store_true", help="keep running after this window closes")
    a = p.parse_args()
    url = f"http://localhost:{a.port}"
    if replace_old(a.port) or (a.background and background(a) == 0):
        if not a.no_browser:
            webbrowser.open(url)
        return 0
    if a.background:
        return 1
    try:
        import uvicorn

        from avlokan.panel.server import create_app
    except ImportError as e:
        print(f"{e}. Run: pip install -r requirements.txt")
        return 1
    state = Path(a.outputs[-1]) / "panel"
    app = create_app([Path(o) for o in a.outputs], state / "decisions.db", state / "cache", version=version(), watch_rain=True)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=a.port, log_level="warning"))
    app.state.quit = lambda: setattr(server, "should_exit", True)
    print(f"Avlokan panel: {url}   (Ctrl+C to stop)")
    if not a.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    server.run()
    return 0 if server.started else 1


if __name__ == "__main__":
    raise SystemExit(main())
