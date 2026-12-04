"""Store sanitized execution summaries and operational feedback."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import cast

from .engine import History, Outcome


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        with closing(self.connect()) as db, db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS executions (
                    id TEXT PRIMARY KEY, summary TEXT NOT NULL, saved_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS observations (
                    task TEXT NOT NULL, component TEXT NOT NULL, latency REAL NOT NULL,
                    reliability REAL NOT NULL, PRIMARY KEY(task, component)
                );
            """)

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=1)

    def history(self) -> History:
        with closing(self.connect()) as db:
            return {
                (task, component): (latency, reliability)
                for task, component, latency, reliability in db.execute(
                    "SELECT task, component, latency, reliability FROM observations"
                )
            }

    def save(self, outcome: Outcome, history: History, *, learn: bool = True) -> None:
        summary = {key: value for key, value in outcome.items() if key != "answer"}
        updated: History = {}
        task = str(outcome["task"])
        events = cast(list[Outcome], outcome["trace"]) if learn else []
        for event in events:
            if "elapsed_ms" not in event or event["status"] == "cancelled":
                continue
            key = (task, str(event["component"]))
            elapsed = cast(float, event["elapsed_ms"])
            success = float(event["status"] == "succeeded")
            latency, reliability = updated.get(key, history.get(key, (elapsed, 0.9)))
            updated[key] = (
                0.8 * latency + 0.2 * elapsed,
                0.8 * reliability + 0.2 * success,
            )
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO executions(id, summary) VALUES (?, ?)",
                (outcome["id"], json.dumps(summary)),
            )
            db.executemany(
                "INSERT INTO observations VALUES (?, ?, ?, ?) ON CONFLICT(task, component) "
                "DO UPDATE SET latency = excluded.latency, reliability = excluded.reliability",
                [
                    (task, key, latency, reliability)
                    for (task, key), (latency, reliability) in updated.items()
                ],
            )
        history.update(updated)

    def get(self, id: str) -> Outcome | None:
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT summary FROM executions WHERE id = ?", (id,)
            ).fetchone()
        return cast(Outcome, json.loads(row[0])) if row else None

    def recent(self) -> list[Outcome]:
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT summary FROM executions ORDER BY rowid DESC LIMIT 200"
            ).fetchall()
        return [json.loads(row[0]) for row in rows]
