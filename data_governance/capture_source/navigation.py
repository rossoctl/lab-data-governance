"""Read retained Source context without loading capture bodies or rebuilding interpretation."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from uuid import UUID

from data_governance import db

from . import native_detail, observations, store

# Metadata queries share a snapshot and the same current association as content.
# Avoid pulling the interpretation document into the catalogue aggregate.
_INPUTS = f"""
    SELECT capture.capture_id, capture.source_id, capture.instance_id, capture.exchange_id,
           capture.phase, capture.created_at, capture.updated_at, capture.input_revision,
           capture.cancelled_at, capture.completed_at, capture.raw_available, capture.permission,
           capture.body_bytes, interpretation.status, {store._PROJECTION_STATUS} AS projection,
           {store._ANALYSIS_STATUS} AS analysis, {store._SOURCE_INTERACTION_ID} AS native_interaction_id,
           publication.revision AS publication_revision, native_leg.leg_type IS NOT NULL AS native_leg,
           context.capture_id AS context_id, context.session_key, context.thread_key, context.exchange_key,
           paired.capture_id AS paired_id, {store._PROCESSING_COLUMNS},
           CASE
               WHEN capture.phase = 'request' AND paired.capture_id IS NULL
                    AND %(observed_at)s::timestamptz - capture.created_at >= make_interval(secs => %(response_window)s)
                    THEN 'timed_out'
               WHEN capture.phase = 'response' THEN CASE
                   WHEN capture.completed_at IS NOT NULL THEN 'complete'
                   WHEN capture.cancelled_at IS NOT NULL THEN 'cancelled'
                   WHEN %(observed_at)s::timestamptz - capture.updated_at >= make_interval(secs => %(stall_window)s) THEN 'stalled'
                   ELSE 'capturing'
               END
           END AS observation
    {store._INPUT_WITH_PAIR}
    WHERE (%(source)s::text IS NULL OR capture.source_id = %(source)s)
      AND (%(session)s::uuid IS NULL OR context.session_key = %(session)s)
      AND (%(thread)s::uuid IS NULL OR context.thread_key = %(thread)s)
"""
_TIME = """
    min(created_at), max(updated_at)
"""
_CAPTURE_COUNTS = """
    count(capture_id), count(DISTINCT (instance_id, exchange_id)) FILTER (WHERE capture_id IS NOT NULL),
    count(DISTINCT session_key), count(DISTINCT thread_key),
    count(capture_id) FILTER (WHERE completed_at IS NULL AND cancelled_at IS NULL),
    count(capture_id) FILTER (WHERE completed_at IS NOT NULL),
    count(capture_id) FILTER (WHERE cancelled_at IS NOT NULL),
    count(capture_id) FILTER (WHERE observation = 'stalled'),
    count(capture_id) FILTER (WHERE observation = 'timed_out'),
    count(capture_id) FILTER (WHERE status IS NULL),
    count(capture_id) FILTER (WHERE status = 'complete'),
    count(capture_id) FILTER (WHERE status IS NOT NULL AND status <> 'complete'),
    count(capture_id) FILTER (WHERE analysis = 'pending'),
    count(capture_id) FILTER (WHERE analysis = 'failed'),
    count(capture_id) FILTER (WHERE analysis = 'current')
"""
_GROUPS = {
    "sessions": "session_key",
    "threads": "thread_key",
}
_GROUP_ORDER = "latest DESC, id"
_SOURCE_GROUP_ORDER = "latest DESC NULLS LAST, id"
_SOURCE_GROUPS = f"""
    inputs AS ({_INPUTS}), members AS (
        SELECT source_id, instance_id FROM inputs
        UNION
        SELECT source_id, instance_id FROM capture_source_instances
        WHERE (%(source)s::text IS NULL OR source_id = %(source)s)
    ), activity AS (
        SELECT source_id, max(updated_at) AS latest FROM inputs GROUP BY source_id
    ), grouped AS (
        SELECT members.source_id AS id, activity.latest, count(*) AS instances
        FROM members LEFT JOIN activity USING (source_id)
        GROUP BY members.source_id, activity.latest
    )
"""

_HARNESS_CLAIMS = """
    WITH claims AS (
        SELECT CASE WHEN lower(matches[1]) LIKE 'codex%%' THEN 'codex'
                    WHEN lower(matches[1]) LIKE 'claude%%' THEN 'claude-code'
                    ELSE lower(matches[1]) END AS name,
               matches[2] AS version, value AS literal,
               lower(header) AS header, min(created_at) AS first_seen, max(created_at) AS last_seen
        FROM capture_inputs
        CROSS JOIN LATERAL jsonb_each(metadata->'headers') AS headers(header, values)
        CROSS JOIN LATERAL jsonb_array_elements_text(values) AS values(value)
        CROSS JOIN LATERAL regexp_match(
            value, '^(codex(?:[_-](?:cli(?:[_-]rs)?|tui|exec|mcp-client))?|claude[_-](?:cli|code)|pi)(?:/([A-Za-z0-9.+_-]{1,128}))?([[:space:]]|$)', 'i'
        ) AS matches
        WHERE source_id = %(source)s AND lower(header) = 'user-agent'
          AND length(value) <= 1024 AND matches[1] IS NOT NULL
        GROUP BY 1, 2, 3, 4
    )
"""


def _summary(row: tuple) -> dict:
    first, last, instances, captures, exchanges, sessions, threads, opened, complete, cancelled, stalled, timed_out, *status = row
    parsing_pending, parsed, parsing_other, analysis_pending, analysis_failed, analysis_current = status
    return {
        "first_observed_at": first.isoformat() if first is not None else None,
        "last_observed_at": last.isoformat() if last is not None else None,
        "counts": {
            "captures": captures, "producer_instances": instances, "exchanges": exchanges,
            "sessions": sessions, "threads": threads,
        },
        "capture": {
            "open": opened, "complete": complete, "cancelled": cancelled, "stalled": stalled, "timed_out": timed_out,
        },
        "parsing": {"pending": parsing_pending, "complete": parsed, "other": parsing_other},
        "analysis": {"pending": analysis_pending, "failed": analysis_failed, "current": analysis_current},
    }


@contextmanager
def read_catalogue(
    source: str | None = None, session: UUID | None = None, thread: UUID | None = None,
) -> Iterator[Browse]:
    with store.read_snapshot() as tx:
        yield Browse(tx, source, session, thread)


class Browse:
    """Browse Source metadata within a consistent read."""

    def __init__(self, tx: db.Transaction, source=None, session=None, thread=None) -> None:
        self.tx = tx
        self.observed_at = observations.now(tx)
        response_window, stall_window = observations.windows()
        self.params = {
            "source": source, "session": session, "thread": thread, "observed_at": self.observed_at,
            "response_window": response_window, "stall_window": stall_window,
        }

    def diagnostics(self, limit: int, offset: int) -> list[store.CaptureInput]:
        return store.list_diagnostics(self.tx, self.params["source"], limit, offset)

    def native_counts(self) -> dict:
        return native_detail.Browse(self.tx, self.params["source"]).counts()

    def state(self) -> tuple[int, int]:
        # A commutative, fixed-memory aggregate over current metadata revisions.
        # No body values are read to determine the state of these catalogues.
        return self.tx.fetch_one(
            f"""
            WITH inputs AS ({_INPUTS})
            SELECT count(*), COALESCE(bit_xor(hashtextextended(row_to_json(inputs)::text, 0)), 0)
            FROM inputs
            """,
            self.params,
        )

    def live_state(self) -> tuple[int, int, int]:
        return self.tx.fetch_one(
            f"""
            WITH inputs AS ({_INPUTS})
            SELECT count(*), COALESCE(bit_xor(hashtextextended(row_to_json(inputs)::text, 0)), 0),
                   COALESCE(bit_xor(hashtextextended(
                       (to_jsonb(inputs) - ARRAY['updated_at', 'input_revision', 'body_bytes'])::text, 0)), 0)
            FROM inputs
            """,
            self.params,
        )

    def registration_state(self) -> tuple[int, int]:
        return self.tx.fetch_one(
            """
            SELECT count(*), COALESCE(bit_xor(hashtextextended(row_to_json(registration)::text, 0)), 0)
            FROM capture_source_instances registration
            WHERE (%(source)s::text IS NULL OR source_id = %(source)s)
            """,
            self.params,
        )

    def _source_groups(self, limit: int, offset: int) -> list[dict]:
        rows = self.tx.fetch_all(
            f"""
            WITH {_SOURCE_GROUPS}, page AS (
                SELECT * FROM grouped
                ORDER BY {_SOURCE_GROUP_ORDER} LIMIT %(limit)s OFFSET %(offset)s
            )
            SELECT page.id, registration.display_name, {_TIME},
                   page.instances, {_CAPTURE_COUNTS}
            FROM page
            LEFT JOIN inputs ON inputs.source_id = page.id
            LEFT JOIN LATERAL (
                SELECT display_name FROM capture_source_instances
                WHERE source_id = page.id
                ORDER BY registered_at DESC, instance_id LIMIT 1
            ) registration ON true
            GROUP BY page.id, page.latest, page.instances, registration.display_name
            ORDER BY {_SOURCE_GROUP_ORDER}
            """,
            self.params | {"limit": limit, "offset": offset},
        )
        return [
            {"id": identifier, "reported_id": identifier, "registered_name": display_name} | _summary(tuple(values))
            for identifier, display_name, *values in rows
        ]

    def groups(self, kind: str, limit: int, offset: int) -> list[dict]:
        if kind == "sources":
            return self._source_groups(limit, offset)
        key = _GROUPS[kind]
        field = {"sessions": "session_id", "threads": "thread_id"}[kind]
        params = self.params | {"limit": limit, "offset": offset, "field": field}
        # Only pre-publication rows need decoding after grouping and paging.
        rows = self.tx.fetch_all(
            f"""
            WITH inputs AS ({_INPUTS}), page AS (
                SELECT {key} AS id, max(updated_at) AS latest, min(context_id::text)::uuid AS representative,
                       {_TIME}, count(DISTINCT instance_id), {_CAPTURE_COUNTS}
                FROM inputs WHERE {key} IS NOT NULL GROUP BY {key}
                ORDER BY {_GROUP_ORDER} LIMIT %(limit)s OFFSET %(offset)s
            )
            SELECT page.*, label.reported_context->'reported_identity'->>%(field)s,
                   CASE WHEN label.reported_context IS NULL THEN label.content END
            FROM page LEFT JOIN capture_interpretations label ON label.capture_id = page.representative
            ORDER BY {_GROUP_ORDER}
            """,
            params,
        )
        items = [
            {
                "id": identifier.hex if isinstance(identifier, UUID) else identifier,
                "reported_id": json.loads(legacy_content)["reported_identity"].get(field)
                if legacy_content is not None else reported,
            } | _summary(tuple(values))
            for identifier, _, _, *values, reported, legacy_content in rows
        ]
        if kind == "threads" and items:
            self._add_thread_labels(items)
        return items

    def restore_group_offset(self, kind: str, selected: str | UUID, offset: int, limit: int) -> int:
        ordering = _SOURCE_GROUP_ORDER if kind == "sources" else _GROUP_ORDER
        ctes = _SOURCE_GROUPS
        if kind != "sources":
            key = _GROUPS[kind]
            ctes = f"""
                inputs AS ({_INPUTS}), grouped AS (
                    SELECT {key} AS id, max(updated_at) AS latest
                    FROM inputs WHERE {key} IS NOT NULL GROUP BY {key}
                )
            """
        row = self.tx.fetch_one(
            f"""
            WITH {ctes}, ranked AS (
                SELECT id, row_number() OVER (ORDER BY {ordering}) - 1 AS position FROM grouped
            )
            SELECT position FROM ranked WHERE id = %(selected)s
            """,
            self.params | {"selected": selected},
        )
        if row is None:
            return 0
        position, = row
        return offset if offset <= position < offset + limit else (position // limit) * limit

    def _add_thread_labels(self, items: list[dict]) -> None:
        # Read all captured claims for the page's threads. A later turn may
        # provide the name or parent that was absent on the representative.
        rows = self.tx.fetch_all(
            f"""
            WITH inputs AS ({_INPUTS}), contexts AS (
                SELECT DISTINCT thread_key, context_id FROM inputs WHERE thread_key = ANY(%(keys)s)
            ), identities AS (
                SELECT contexts.thread_key, COALESCE(label.reported_context, convert_from(label.content, 'UTF8')::jsonb)
                    ->'reported_identity' AS identity
                FROM contexts JOIN capture_interpretations label ON label.capture_id = contexts.context_id
            ), claims AS (
                SELECT thread_key, CASE WHEN btrim(identity->>'agent_name') <> ''
                           THEN identity->>'agent_name' END AS agent_name,
                       CASE WHEN btrim(identity->>'parent_thread_id') <> ''
                             AND identity->>'parent_thread_id' <> identity->>'thread_id'
                           THEN identity->>'parent_thread_id' END AS parent_thread_id
                FROM identities
            )
            SELECT thread_key,
                   CASE WHEN count(DISTINCT agent_name) = 1 THEN min(agent_name) END,
                   CASE WHEN count(DISTINCT parent_thread_id) = 1 THEN min(parent_thread_id) END
            FROM claims GROUP BY thread_key
            """,
            self.params | {"keys": [UUID(item["id"]) for item in items]},
        )
        by_id = {identifier.hex: (agent_name, parent) for identifier, agent_name, parent in rows}
        for item in items:
            agent_name, parent = by_id.get(item["id"], (None, None))
            if agent_name is not None:
                item["agent_name"] = agent_name
            if parent is not None:
                item["parent_thread_id"] = parent

    def captures_page_state(self) -> tuple[int, int]:
        # The cursor depends on exchange order and membership. Saving a
        # counterpart or interpreting a phase leaves the exchange on its page.
        return self.tx.fetch_one(
            """
            WITH exchanges AS (
                SELECT instance_id, exchange_id, min(created_at) AS first_observed
                FROM capture_inputs WHERE source_id = %(source)s
                GROUP BY instance_id, exchange_id
            )
            SELECT count(*), COALESCE(bit_xor(hashtextextended(row_to_json(exchanges)::text, 0)), 0)
            FROM exchanges
            """,
            self.params,
        )

    def captures(self, limit: int, offset: int) -> tuple[list[dict], int]:
        rows = self.tx.fetch_all(
            f"""
            WITH inputs AS ({_INPUTS}), exchanges AS (
                SELECT instance_id, exchange_id, min(created_at) AS first_observed, max(updated_at),
                       bool_or(phase = 'request') AS request_saved,
                       bool_or(phase = 'response') AS response_saved,
                       bool_or(phase = 'request' AND native_leg) AS native_request,
                       bool_or(phase = 'response' AND native_leg) AS native_response,
                       max(observation) AS response_state
                FROM inputs
                GROUP BY instance_id, exchange_id
            )
            SELECT *, count(*) OVER ()
            FROM exchanges
            ORDER BY first_observed DESC, instance_id, exchange_id
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            self.params | {"limit": limit, "offset": offset},
        )
        return [
            {
                "producer_instance_id": instance, "reported_id": exchange,
                "first_observed_at": first.isoformat(), "last_observed_at": last.isoformat(),
                "phases": phases(request, response, native_request, native_response),
                "response_state": state or "waiting",
            }
            for instance, exchange, first, last, request, response, native_request, native_response, state, _ in rows
        ], rows[0][-1] if rows else 0

    def exchanges(self, limit: int, offset: int) -> list[dict]:
        rows = self.tx.fetch_all(
            f"""
            WITH inputs AS ({_INPUTS})
            SELECT session_key, thread_key, exchange_key, instance_id, exchange_id,
                   min(created_at) FILTER (WHERE phase = 'request') AS request_time,
                   {_TIME}, count(DISTINCT instance_id), {_CAPTURE_COUNTS},
                   bool_or(phase = 'request'), bool_or(phase = 'response'), max(observation),
                   bool_or(phase = 'request' AND native_leg), bool_or(phase = 'response' AND native_leg),
                   max(native_interaction_id)
            FROM inputs WHERE exchange_key IS NOT NULL
            GROUP BY session_key, thread_key, exchange_key, instance_id, exchange_id
            ORDER BY request_time DESC NULLS LAST, exchange_key
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            self.params | {"limit": limit, "offset": offset},
        )
        return [
            {
                "id": exchange.hex, "reported_id": reported, "producer_instance_id": instance,
                "session_id": session.hex, "thread_id": thread.hex,
                "request_captured_at": request_time.isoformat() if request_time else None,
                "phases": phases(request, response, native_request, native_response),
                "response_state": observation or "waiting", "native_interaction_id": interaction_id,
            } | _summary(tuple(summary))
            for (
                session, thread, exchange, instance, reported, request_time, *summary,
                request, response, observation, native_request, native_response, interaction_id,
            ) in rows
        ]

    def harness(self, limit: int, offset: int) -> tuple[int, list, list[dict]]:
        count, identities = self.tx.fetch_one(
            _HARNESS_CLAIMS + """
            SELECT count(*), (SELECT jsonb_agg(jsonb_build_array(name, version)) FROM (
                SELECT DISTINCT name, version FROM claims ORDER BY name, version LIMIT 2
            ) AS identities) FROM claims
            """,
            self.params,
        )
        rows = self.tx.fetch_all(
            _HARNESS_CLAIMS + """
            SELECT * FROM claims ORDER BY last_seen DESC, name, version, literal, header
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            self.params | {"limit": limit, "offset": offset},
        )
        return count, identities or [], [
            {
                "name": name, "version": version, "literal": literal, "assurance": "reported",
                "source": {"kind": "safe_header", "name": header},
                "first_observed_at": first.isoformat(), "last_observed_at": last.isoformat(),
            }
            for name, version, literal, header, first, last in rows
        ]


def phases(request: bool, response: bool, native_request: bool, native_response: bool) -> dict:
    return {
        "request": {"saved": request, "native_leg": native_request},
        "response": {"saved": response, "native_leg": native_response},
    }


def response_state(capture: store.CaptureInput, observed_at: datetime) -> str:
    if capture.phase == "response":
        if capture.completed_at:
            return "complete"
        if capture.cancelled_at:
            return "cancelled"
        return "stalled" if observations.stall_deadline(capture.updated_at) <= observed_at else "capturing"
    return "timed_out" if observations.missing_deadline(capture.created_at) <= observed_at else "waiting"


def capture_history(capture: store.CaptureInput, observed_at: datetime) -> list[dict]:
    history = [observations.event(f"{capture.phase}_created", capture.created_at)] + capture.observation_history
    if capture.completed_at and capture.phase == "response":
        history.append(observations.event("ready", capture.completed_at))
    if capture.cancelled_at:
        history.append(observations.event("cancelled", capture.cancelled_at))
    state = response_state(capture, observed_at)
    if capture.phase == "response" and state == "stalled":
        history.append(observations.event("stalled", observations.stall_deadline(capture.updated_at)))
    if capture.phase == "request" and capture.paired_capture_id is None and state == "timed_out":
        history.append(observations.event("timed_out", observations.missing_deadline(capture.created_at)))
    return history


def latest_history(items: list[dict]) -> list[dict]:
    return sorted(
        items, key=lambda item: datetime.fromisoformat(item["observed_at"]), reverse=True,
    )[:observations.HISTORY_LIMIT]
