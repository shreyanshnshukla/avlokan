"""Starting in the background, starting twice, updating, and closing."""

import importlib.util
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("panel_script", ROOT / "scripts" / "panel.py")
panel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(panel)


def test_background_panel_outlives_its_starter_and_closes_on_request(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cmd = [sys.executable, str(ROOT / "scripts/panel.py"), "--background", "--no-browser", "--port", str(port),
           "--outputs", str(tmp_path / "a"), str(tmp_path / "b")]
    assert subprocess.run(cmd, timeout=90).returncode == 0      # the starter is gone...
    try:
        first = panel.ask(port, "/api/about")
        assert first == {"version": panel.version(), "surveying": False}   # ...and the panel is not
        again = subprocess.run(cmd, timeout=90, capture_output=True, text=True)
        assert again.returncode == 0 and "already running" in again.stdout
    finally:
        panel.ask(port, "/api/quit", {})
    for _ in range(100):
        if panel.ask(port, "/api/about") is None:
            return
        time.sleep(.1)
    raise AssertionError("still running")


def test_an_update_replaces_an_idle_panel_but_never_interrupts_a_survey(monkeypatch):
    calls = []

    def fake(surveying):
        def ask(port, path, body=None):
            calls.append(path)
            return None if "/api/quit" in calls else json.loads(json.dumps({"version": "old", "surveying": surveying}))
        return ask

    monkeypatch.setattr(panel, "ask", fake(True))
    assert panel.replace_old(1) and "/api/quit" not in calls
    calls.clear()
    monkeypatch.setattr(panel, "ask", fake(False))
    assert not panel.replace_old(1) and "/api/quit" in calls
