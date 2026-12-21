"""Bounded projections over committed run state."""

import sqlite3
from dataclasses import dataclass

from queue_analytics.store.db import Database
from queue_analytics.store.repo import owned_run


@dataclass(frozen=True, slots=True)
class RunView:
    run: sqlite3.Row
    health: sqlite3.Row | None
    counts: dict[str, int]
    dwell: list[float]
    join_times: list[float]
    till_times: list[float]


class ReadModel:
    def __init__(self, database: Database) -> None:
        self._database = database

    def summary(self, run: str, *, owner: str) -> RunView:
        with self._database.connect() as db:
            db.execute("BEGIN")
            record = owned_run(db, run, owner)
            health = db.execute("SELECT * FROM processing_health WHERE run_id=?", (run,)).fetchone()
            counts = dict(
                db.execute(
                    "SELECT outcome,count(*) FROM queue_transitions WHERE run_id=? GROUP BY outcome", (run,)
                ).fetchall()
            )
            dwell = [
                float(row[0])
                for row in db.execute(
                    "SELECT dwell FROM queue_transitions WHERE run_id=? AND dwell IS NOT NULL", (run,)
                )
            ]
            join_times: list[float] = []
            till_times: list[float] = []
            for seconds, outcome in db.execute(
                "SELECT seconds, outcome FROM queue_transitions WHERE run_id=? "
                "AND outcome IN ('ENTERED_QUEUE', 'REACHED_SERVICE')",
                (run,),
            ):
                (join_times if outcome == "ENTERED_QUEUE" else till_times).append(float(seconds))
            return RunView(record, health, counts, dwell, join_times, till_times)

    def events(self, run: str, limit: int, offset: int) -> list[sqlite3.Row]:
        with self._database.connect() as db:
            return db.execute(
                """SELECT event_id AS eventId,seconds AS mediaSeconds,outcome,confidence,dwell AS dwellSeconds
                FROM queue_transitions WHERE run_id=? ORDER BY seconds,event_id LIMIT ? OFFSET ?""",
                (run, limit, offset),
            ).fetchall()

    def timeline(self, run: str, start: int, end: int) -> list[sqlite3.Row]:
        with self._database.connect() as db:
            return db.execute(
                """WITH outcomes AS (
                    SELECT CAST(seconds AS INTEGER) AS second,
                           SUM(outcome = 'ENTERED_QUEUE') AS joins,
                           SUM(outcome = 'REACHED_SERVICE') AS reached,
                           SUM(outcome = 'LEFT_UNSERVED') AS side,
                           SUM(outcome = 'LOST') AS lost
                    FROM queue_transitions
                    WHERE run_id=? AND seconds>=? AND seconds<?
                    GROUP BY CAST(seconds AS INTEGER)
                )
                SELECT samples.second AS mediaSeconds, samples.length AS observedQueueLength, samples.confidence,
                       COALESCE(joins, 0) AS joinCount, COALESCE(reached, 0) AS reachedTill,
                       COALESCE(side, 0) AS leftUnserved, COALESCE(lost, 0) AS lost
                FROM queue_aggregate_windows AS samples LEFT JOIN outcomes USING (second)
                WHERE samples.run_id=? AND samples.second BETWEEN ? AND ? ORDER BY samples.second""",
                (run, start, end + 1, run, start, end),
            ).fetchall()
