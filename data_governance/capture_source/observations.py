"""Time-derived response observations and their bounded retained history."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

from data_governance import db

HISTORY_LIMIT = 500


def now(tx: db.Transaction) -> datetime:
    observed_at, = tx.fetch_one("SELECT clock_timestamp()")
    return observed_at.astimezone(UTC)


def _window(name: str, default: int) -> int:
    try:
        seconds = int(os.environ.get(name, str(default)))
    except ValueError:
        return default
    return seconds if 0 <= seconds < 2**31 else default


def windows() -> tuple[int, int]:
    return (
        _window("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", 1200),
        _window("DG_CAPTURE_RESPONSE_STALL_SECONDS", 600),
    )


def missing_deadline(accepted_at: datetime) -> datetime:
    return accepted_at.astimezone(UTC) + timedelta(seconds=windows()[0])


def stall_deadline(activity_at: datetime) -> datetime:
    return activity_at.astimezone(UTC) + timedelta(seconds=windows()[1])


def event(kind: str, at: datetime) -> dict[str, str]:
    return {"kind": kind, "observed_at": at.astimezone(UTC).isoformat()}


def retain(history: list, *events: dict) -> list:
    return (history + list(events))[-HISTORY_LIMIT:]
