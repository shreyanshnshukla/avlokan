"""Runs surveys for the panel, one after another, and reports how far they are.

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
        places = ["--places", str(roots[-1] / "lakes.json")]
        return [("Finding the lake", [*py, "scripts/find_lakes.py", *places]),
                ("Measuring satellite images", [*py, "scripts/run_water_timeseries.py", "--lake", key,
                                                "--start", "2017-01-01", "--out", str(roots[0]), *places]),
                ("Saving pictures for the timeline", [*py, "scripts/lake_timeline.py", "--lake", key,
                                                      "--outputs", *map(str, roots), *places])]
    if kind == "hills":
        return [("Looking for landslides", [*py, "scripts/p5_landslide.py", "--place", key, "--out", str(roots[-1])])]
    if kind == "mountains":
        return [("Reading the rain forecast", [*py, "scripts/p5_rain.py", "--out", str(roots[-1])])]
    out = ["--area", key, "--out", str(roots[-1])]
    return [("Mapping new construction", [*py, "scripts/p2_detect_change.py", *out, "--method", "landcover"]),
            ("Checking construction near water", [*py, "scripts/p3_flag_encroachment.py", *out]),
            ("Reading flood history from radar", [*py, "scripts/p4_flood.py", *out, "--years", "2023-2026"])]


class Awake:
    """Keeps Windows from going to sleep in the middle of a survey. The screen
    may still turn off, and closing the lid still does whatever it is set to."""

    def _set(self, flags):
        if os.name == "nt":
            import ctypes

            ctypes.windll.kernel32.SetThreadExecutionState(flags)

    def __enter__(self):
        self._set(0x80000000 | 0x00000001)  # continuous, system required

    def __exit__(self, *_):
        self._set(0x80000000)


class Jobs:
    def __init__(self, roots: list[Path], log_dir: Path, planner=plan):
        self.roots, self.log_dir, self.planner = [Path(r).resolve() for r in roots], Path(log_dir), planner
        self.lock = threading.Lock()
        self.job: dict | None = None
        self.queue: deque[tuple[str, str, str]] = deque()
        self.results: dict[str, dict] = {}  # how the last survey of each place ended
        self.proc: subprocess.Popen | None = None
        self.thread: threading.Thread | None = None
        self.tail: deque[str] = deque(maxlen=12)

    def state(self) -> dict | None:
        with self.lock:
            return self.job and self.job | {"tail": list(self.tail), "results": dict(self.results),
                                            "queue": [{"site": k, "name": n} for k, _, n in self.queue]}

    def start(self, *places: tuple[str, str, str]) -> dict:
        """Survey these places in turn: (key, kind, name) each."""
        if self.thread and self.job and self.job["status"] == "stopped":
            self.thread.join(20)  # let the stopped one finish its bookkeeping first
        with self.lock:
            if self.job and self.job["status"] == "running":
                raise Busy(f"{self.job['name']} is still being surveyed. Wait for it to finish, or stop it first.")
            self.queue = deque(places)
            self.thread = threading.Thread(target=self._run, args=(self._next(),), daemon=True)
            self.thread.start()
        return self.state()

    def _next(self) -> list:
        """Take the next place off the queue. Call with the lock held."""
        key, kind, name = self.queue.popleft()
        steps = self.planner(key, kind, self.roots)
        self.tail.clear()
        self.results.pop(key, None)
        self.job = {"site": key, "name": name, "status": "running", "step": 1, "steps": len(steps),
                    "doing": steps[0][0], "done": None, "of": None,
                    "started": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        return steps

    def _end(self, status: str, why: str | None = None) -> list | None:
        """Close this place and move on. One failure doesn't cost the rest of
        the queue; stopping does."""
        with self.lock:
            if self.job["status"] == "stopped":
                status, why = "stopped", None
                self.queue.clear()
            self.results[self.job["site"]] = {"status": status, "why": why, "tail": list(self.tail)}
            if self.queue:
                return self._next()
            self.job.update({"status": status} | ({"why": why} if why else {}))
            return None

    def _run(self, steps):
        self.log_dir.mkdir(parents=True, exist_ok=True)
        first = True
        with Awake():
            while steps:
                try:
                    status, why = self._place(steps, "w" if first else "a")
                except Exception as e:  # never leave a dead job looking alive
                    with self.lock:
                        self.tail.append(f"{type(e).__name__}: {e}")
                    status, why = "failed", explain(self.tail)
                steps, first = self._end(status, why), False

    def _place(self, steps, mode: str) -> tuple[str, str | None]:
        env = os.environ | {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "MPLBACKEND": "Agg"}
        # Its own process group, so stopping also stops whatever it started.
        group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
                 if os.name == "nt" else {"start_new_session": True})
        with (self.log_dir / "last_survey.log").open(mode, encoding="utf-8") as log:
            log.write(f"== {self.job['name']}\n")
            for i, (doing, cmd) in enumerate(steps, 1):
                with self.lock:
                    if self.job["status"] != "running":
                        return "stopped", None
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
                    return "failed", explain(self.tail)
        return "done", None

    def stop(self) -> dict | None:
        with self.lock:
            if not self.job or self.job["status"] != "running":
                return self.job
            self.job["status"] = "stopped"
            self.queue.clear()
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
