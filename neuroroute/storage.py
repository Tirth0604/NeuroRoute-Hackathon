"""Store sanitized execution summaries and operational feedback."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import cast

from .engine import PROVIDER_FAILURES, History, Outcome
from .learning import Weights

RETENTION_DAYS = 30
MAX_EXECUTIONS = 10_000
PRUNE_EVERY = 500


def learn(outcome: Outcome, history: History) -> History:
    """Fold one execution into the operational averages and return what changed.

    Only provider faults lower reliability, and only finished calls inform the
    latency. A request that ran out of its own budget says nothing about either.
    """
    updated: History = {}
    task = str(outcome["task"])
    for event in cast(list[Outcome], outcome["trace"]):
        if "elapsed_ms" not in event or event.get("event") != "node":
            continue
        succeeded = event["status"] == "succeeded"
        if not succeeded and event.get("failure") not in PROVIDER_FAILURES:
            continue
        key = (task, str(event["component"]))
        elapsed = cast(float, event["elapsed_ms"])
        known = updated.get(key) or history.get(key)
        latency, reliability = known or (elapsed, 0.9)
        if succeeded and not event.get("truncated"):
            latency = 0.8 * latency + 0.2 * elapsed
        reliability = 0.8 * reliability + 0.2 * succeeded
        if succeeded:
            # One successful call is enough to make a provider eligible again.
            reliability = max(0.6, reliability)
        updated[key] = (latency, reliability)
    history.update(updated)
    return updated


class Store:
    def __init__(self, path: Path, retention_days: int = RETENTION_DAYS) -> None:
        self.path = path
        self.retention_days = retention_days
        self.saves = 0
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
                CREATE TABLE IF NOT EXISTS routing (
                    arm TEXT NOT NULL, signal TEXT NOT NULL, weight REAL NOT NULL,
                    precision REAL NOT NULL, PRIMARY KEY(arm, signal)
                );
            """)
            self.prune(db)

    def prune(self, db: sqlite3.Connection) -> None:
        db.execute(
            "DELETE FROM executions WHERE saved_at < datetime('now', ?)",
            (f"-{self.retention_days} days",),
        )
        db.execute(
            "DELETE FROM executions WHERE rowid <= "
            "(SELECT MAX(rowid) FROM executions) - ?",
            (MAX_EXECUTIONS,),
        )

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

    def routing(self) -> Weights:
        with closing(self.connect()) as db:
            return {
                (arm, signal): (weight, precision)
                for arm, signal, weight, precision in db.execute(
                    "SELECT arm, signal, weight, precision FROM routing"
                )
            }

    def save_routing(self, db: sqlite3.Connection, routes: Weights) -> None:
        db.executemany(
            "INSERT INTO routing VALUES (?, ?, ?, ?) ON CONFLICT(arm, signal) "
            "DO UPDATE SET weight = excluded.weight, precision = excluded.precision",
            [(*key, *value) for key, value in routes.items()],
        )

    def save_feedback(self, outcome: Outcome, routes: Weights) -> None:
        with closing(self.connect()) as db, db:
            db.execute(
                "UPDATE executions SET summary = ? WHERE id = ?",
                (json.dumps(outcome), outcome["id"]),
            )
            self.save_routing(db, routes)

    def save(
        self, outcome: Outcome, updated: History, routes: Weights | None = None
    ) -> None:
        summary = {key: value for key, value in outcome.items() if key != "answer"}
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO executions(id, summary) VALUES (?, ?)",
                (outcome["id"], json.dumps(summary)),
            )
            db.executemany(
                "INSERT INTO observations VALUES (?, ?, ?, ?) ON CONFLICT(task, component) "
                "DO UPDATE SET latency = excluded.latency, reliability = excluded.reliability",
                [
                    (task, component, latency, reliability)
                    for (task, component), (latency, reliability) in updated.items()
                ],
            )
            self.save_routing(db, routes or {})
            self.saves += 1
            if self.saves % PRUNE_EVERY == 0:
                self.prune(db)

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
