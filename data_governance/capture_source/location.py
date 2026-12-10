"""Stable Source read paths for captured exchanges with usable reported context."""

from __future__ import annotations

import json
from dataclasses import dataclass
from uuid import UUID, uuid5

_SOURCE_KEYS = UUID("e82a19e0-a638-45bd-a9ef-4d607ed5433b")


@dataclass(frozen=True)
class Location:
    session_key: UUID
    thread_key: UUID
    exchange_key: UUID

    def exchange(self, source_id: str) -> str:
        return (
            f"/api/sources/{source_id}/sessions/{self.session_key.hex}/threads/{self.thread_key.hex}"
            f"/exchanges/{self.exchange_key.hex}"
        )


    def leg(self, source_id: str, phase: str) -> str:
        return f"{self.exchange(source_id)}/{phase}"


def location_for(
    source_id: str, instance_id: str, exchange_id: str, session_id: str | None, thread_id: str | None,
) -> Location | None:
    if session_id is None or thread_id is None:
        return None

    def key(*parts: str) -> UUID:
        return uuid5(_SOURCE_KEYS, json.dumps(parts, ensure_ascii=True, separators=(",", ":")))

    return Location(
        key("session", source_id, session_id),
        key("thread", source_id, session_id, thread_id),
        key("exchange", source_id, instance_id, exchange_id),
    )
