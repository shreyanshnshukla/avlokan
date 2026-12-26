"""Open the Avlokan panel in your browser.

    python scripts/panel.py

Reads whatever the other scripts have written to outputs/ and outputs_lake/.
Decisions are kept in outputs/panel/decisions.db.
"""

from __future__ import annotations

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8017)
    p.add_argument("--outputs", nargs="*", default=[str(ROOT / "outputs_lake"), str(ROOT / "outputs")])
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args()
    try:
        import uvicorn

        from avlokan.panel.server import create_app
    except ImportError as e:
        print(f"{e}. Run: pip install -r requirements.txt")
        return 1
    import socket

    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", a.port)) == 0:  # started twice: show the one that's running
            print("Avlokan is already running. Opening it.")
            if not a.no_browser:
                webbrowser.open(f"http://localhost:{a.port}")
            return 0
    state = Path(a.outputs[-1]) / "panel"
    app = create_app([Path(o) for o in a.outputs], state / "decisions.db", state / "cache")
    url = f"http://localhost:{a.port}"
    print(f"Avlokan panel: {url}   (Ctrl+C to stop)")
    if not a.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
