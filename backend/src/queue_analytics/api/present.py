"""HTTP projections of estimated measurements and their freshness."""

import datetime
import json
import sqlite3
import time
from typing import Any

from queue_analytics.domain.summary import WaitHistory, dwell_samples, forecast_wait
from queue_analytics.store.read import RunView
from queue_analytics.version import ALGORITHM_VERSION


def stamp(epoch: float | None) -> str | None:
    return None if epoch is None else datetime.datetime.fromtimestamp(epoch, datetime.UTC).isoformat()


def queue_item(row: sqlite3.Row) -> dict[str, Any]:
    return {"id": row["id"], "version": row["version"], **json.loads(row["payload"])}


def run_item(row: sqlite3.Row) -> dict[str, Any]:
    config = json.loads(row["config"])
    return {
        "id": row["id"],
        "queueId": row["queue_id"],
        "configVersion": row["config_version"],
        "status": row["status"],
        "createdAt": stamp(row["created"]),
        "name": config["name"],
        "clipId": config["sourceId"],
        "timezone": config["timezone"],
        "detector": config["detector"],
        "tracker": config.get("tracker", "greedy"),
        "algorithmVersion": ALGORITHM_VERSION,
    }


def _freshness(view: RunView, max_age: float) -> str:
    status = view.run["status"]
    if status in {"INTERRUPTED", "STOPPED", "FAILED"}:
        return "stale" if view.health is not None and view.health["last_usable"] is not None else "unknown"
    if view.health is None or view.health["last_usable"] is None:
        return "unknown"
    if status == "COMPLETED":
        return "final" if view.health["length"] is not None else "stale"
    if view.health["length"] is None or time.time() - view.health["last_usable"] > max_age:
        return "stale"
    return "live"


def summary(view: RunView, max_age: float, *, latency: tuple[float, float] | None = None) -> dict[str, Any]:
    freshness = _freshness(view, max_age)
    health, counts = view.health, view.counts
    as_of = stamp(health["last_usable"]) if health else None
    usable = health if freshness in {"live", "final"} else None
    dwell = dwell_samples(view.dwell)
    window_s = float(json.loads(view.run["config"]).get("waitWindowSeconds", 60.0))
    wait = forecast_wait(
        freshness,
        usable["length"] if usable else None,
        health["seconds"] if health else None,
        WaitHistory(view.join_times, view.till_times),
        window_seconds=window_s,
    )
    return {
        **run_item(view.run),
        "estimated": True,
        "freshness": freshness,
        "hasData": as_of is not None,
        "asOf": as_of,
        "observedQueueLength": usable["length"] if usable else None,
        "confidence": usable["confidence"] if usable else None,
        "mediaSeconds": health["seconds"] if health else None,
        "unusableFrames": health["unusable"] if health else 0,
        "joinCount": counts.get("ENTERED_QUEUE", 0),
        "departCount": {
            "reachedService": counts.get("REACHED_SERVICE", 0),
            "leftUnserved": counts.get("LEFT_UNSERVED", 0),
            "lost": counts.get("LOST", 0),
        },
        "dwellSecondsP50": dwell.p50,
        "dwellSecondsP90": dwell.p90,
        "sampleCount": dwell.count,
        "estimatedWaitSeconds": wait.wait_seconds,
        "waitReason": wait.reason,
        "arrivalRatePerMinute": wait.arrival_rate_per_minute,
        "waitWindowSeconds": wait.window_seconds,
        "latencyMsP50": latency[0] if latency else None,
        "latencyMsP95": latency[1] if latency else None,
        "errorCode": view.run["error"],
    }
