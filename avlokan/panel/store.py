"""Decisions about alerts: an append-only log in SQLite.

Nothing is overwritten. An alert's status is simply the latest entry, so the
file always shows who decided what, when, and why.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

# What can follow what. A report can only go out after a person confirmed the
# finding; there is no path from "new" to "sent".
NEXT = {
    "new": ["checking", "confirmed", "dismissed"],
    "checking": ["confirmed", "dismissed"],
    "confirmed": ["sent", "dismissed"],
    "sent": ["resolved"],
    "dismissed": ["checking"],
    "resolved": ["checking"],
}
NEEDS_NOTE = {"confirmed", "dismissed", "resolved"}


class Refused(ValueError):
    """The change isn't allowed; the message says why, for the person."""


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._db()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS log (
                n INTEGER PRIMARY KEY AUTOINCREMENT, alert_id TEXT NOT NULL, status TEXT NOT NULL,
                person TEXT NOT NULL, note TEXT NOT NULL, at TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS by_alert ON log(alert_id, n)")

    def _db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def history(self, alert_id: str) -> list[dict]:
        with closing(self._db()) as db:
            rows = db.execute("SELECT status, person, note, at FROM log WHERE alert_id=? ORDER BY n", (alert_id,))
            return [dict(r) for r in rows]

    def statuses(self) -> dict[str, str]:
        with closing(self._db()) as db:
            return {r["alert_id"]: r["status"] for r in db.execute(
                "SELECT alert_id, status FROM log WHERE n IN (SELECT MAX(n) FROM log GROUP BY alert_id)")}

    def record(self, alert_id: str, status: str, person: str, note: str = "") -> list[dict]:
        person, note = person.strip()[:80], note.strip()[:2000]
        if not person:
            raise Refused("Enter your name so the record shows who decided.")
        if status in NEEDS_NOTE and not note:
            raise Refused("Add a note saying what this is based on.")
        with closing(self._db()) as db, db:
            db.execute("BEGIN IMMEDIATE")  # two people can't both act on the same old status
            row = db.execute("SELECT status FROM log WHERE alert_id=? ORDER BY n DESC LIMIT 1", (alert_id,)).fetchone()
            now = row["status"] if row else "new"
            if status not in NEXT.get(now, []):
                raise Refused(f"This alert is {now}; it can't go straight to {status}.")
            db.execute("INSERT INTO log (alert_id, status, person, note, at) VALUES (?,?,?,?,?)",
                       (alert_id, status, person, note, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        return self.history(alert_id)
