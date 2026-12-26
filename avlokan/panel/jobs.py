"""Runs surveys for the panel, one at a time, and reports how far they are.

The page can only name a place. What gets run for it is decided here, so
nothing typed or sent by a browser ever reaches a command line.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import threading
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STEP = re.compile(r"^\s*(?:scene )?(\d+)/(\d+)\b")


REASONS = [
    (re.compile(r"No space left|Errno 28|WinError 112", re.I), "The disk is full. Free up some space and try again."),
    (re.compile(r"No lake found inside the frame", re.I), "No lake was found inside the white frame, so its position needs fixing."),
    (re.compile(r"Max retries|NameResolution|ConnectionPool|ConnectionError|APIError|ConnectTimeout|internet connection", re.I),
     "The satellite service couldn't be reached. Check the internet connection and try again."),
    (re.compile(r"No module named", re.I), "A library is missing. Close the panel and start Avlokan again to install it."),
]


def explain(lines) -> str:
    text = "\n".join(lines)
    return next((why for pattern, why in REASONS if pattern.search(text)), "Something went wrong during the survey.")


class Busy(RuntimeError):
    pass


def plan(key: str, kind: str, roots: list[Path]) -> list[tuple[str, list[str]]]:
    """[(what the person reads, command)] for one place."""
    py = [sys.executable, "-u"]
    if kind == "lake":
        return [("Measuring satellite images", [*py, "scripts/run_water_timeseries.py", "--lake", key,
                                                "--start", "2017-01-01", "--out", str(roots[0])]),
                ("Saving pictures for the timeline", [*py, "scripts/lake_timeline.py", "--lake", key,
                                                      "--outputs", *map(str, roots)])]
    out = ["--area", key, "--out", str(roots[-1])]
    return [("Mapping new construction", [*py, "scripts/p2_detect_change.py", *out, "--method", "landcover"]),
            ("Checking construction near water", [*py, "scripts/p3_flag_encroachment.py", *out]),
            ("Reading flood history from radar", [*py, "scripts/p4_flood.py", *out, "--years", "2023-2026"])]


class Jobs:
    def __init__(self, roots: list[Path], log_dir: Path, planner=plan):
        self.roots, self.log_dir, self.planner = [Path(r).resolve() for r in roots], Path(log_dir), planner
        self.lock = threading.Lock()
        self.job: dict | None = None
        self.proc: subprocess.Popen | None = None
        self.tail: deque[str] = deque(maxlen=12)

    def state(self) -> dict | None:
        with self.lock:
            return self.job and self.job | {"tail": list(self.tail)}

    def start(self, key: str, kind: str, name: str) -> dict:
        with self.lock:
            if self.job and self.job["status"] == "running":
                raise Busy(f"{self.job['name']} is still being surveyed. One place at a time.")
            steps = self.planner(key, kind, self.roots)
            self.tail.clear()
            self.job = {"site": key, "name": name, "status": "running", "step": 1, "steps": len(steps),
                        "doing": steps[0][0], "done": None, "of": None,
                        "started": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        threading.Thread(target=self._run, args=(steps,), daemon=True).start()
        return self.state()

    def _set(self, **kw):
        with self.lock:
            self.job.update(kw)

    def _run(self, steps):
        self.log_dir.mkdir(parents=True, exist_ok=True)
        env = os.environ | {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "MPLBACKEND": "Agg"}
        # Its own process group, so stopping also stops whatever it started.
        group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
                 if os.name == "nt" else {"start_new_session": True})
        try:
            with (self.log_dir / "last_survey.log").open("w", encoding="utf-8") as log:
                for i, (doing, cmd) in enumerate(steps, 1):
                    with self.lock:
                        if self.job["status"] != "running":
                            return
                        self.job.update(step=i, doing=doing, done=None, of=None)
                        self.proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE,
                                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True,
                                                     encoding="utf-8", errors="replace", **group)
                    for line in self.proc.stdout:
                        log.write(line)
                        log.flush()
                        line = line.rstrip()
                        if not line:
                            continue
                        m = STEP.match(line)
                        with self.lock:
                            self.tail.append(line[:300])
                            if m:
                                self.job.update(done=int(m[1]), of=int(m[2]))
                    if self.proc.wait() != 0:
                        with self.lock:
                            if self.job["status"] == "running":
                                self.job.update(status="failed", why=explain(self.tail))
                        return
            self._set(status="done")
        except Exception as e:  # never leave a dead job looking alive
            with self.lock:
                self.tail.append(f"{type(e).__name__}: {e}")
                self.job.update(status="failed", why=explain(self.tail))

    def stop(self) -> dict | None:
        with self.lock:
            if not self.job or self.job["status"] != "running":
                return self.job
            self.job["status"] = "stopped"
            p = self.proc
        if p and p.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        return self.state()
