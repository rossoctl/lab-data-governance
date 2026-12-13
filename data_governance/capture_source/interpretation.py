"""Bounded protocol interpretation and reported claims used by Source reads."""

from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass

from data_governance.json_numbers import decimal_number

from .location import Location, location_for
from .review_parser import DEFAULT_LIMITS, ReviewParser, _reject_constant, _reported_members
from .store import CaptureInput

MAX_BODY_BYTES = 262_144
SCHEMA_VERSION = 1
PARSER_VERSION = "responses-10"
MAPPING_VERSION = "content-1"
_METADATA_FIELDS = {
    "session_id", "thread_id", "parent_thread_id", "agent_name", "turn_id",
    "root_turn_id", "parent_turn_id", "subagent_kind", "request_kind",
}
_METADATA_ALIASES = {
    "session-id": "session_id",
    "x-codex-session-id": "session_id",
    "thread-id": "thread_id",
    "x-client-request-id": "thread_id",
    "x-codex-thread-id": "thread_id",
    "x-codex-parent-thread-id": "parent_thread_id",
    "x-openai-subagent": "subagent_kind",
}
_TURN_KEY = "x-codex-turn-metadata"


@dataclass(frozen=True)
class Interpreted:
    data: dict
    location: Location | None


def configured_limits() -> dict[str, int]:
    limits = {
        name: int(os.environ.get(f"CAPTURE_{name.upper()}", default))
        for name, default in DEFAULT_LIMITS.items()
    }
    if any(limit <= 0 for limit in limits.values()):
        raise ValueError("Capture parser limits must be positive integers")
    return limits


def _usable_label(value: object) -> bool:
    return (
        isinstance(value, str) and 0 < len(value) <= 512 and "\x00" not in value
        and all(not 0xD800 <= ord(character) <= 0xDFFF for character in value)
    )


def _pointer_key(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


class _ReportedObject(dict):
    """Keep repeated canonical fields alongside the literal containing them."""

    def __init__(self, members: list[tuple[str, object]]) -> None:
        super().__init__(members)
        self.members = members


_REPORTED_JSON = json.JSONDecoder(
    parse_constant=_reject_constant, parse_float=decimal_number, object_pairs_hook=_ReportedObject,
)


def _claims(headers: dict, parser: ReviewParser) -> tuple[list[dict], dict, dict]:
    claims = []
    field_priority: dict[str, int] = {}
    field_claims: dict[str, list[tuple[int, str]]] = {}

    def add(
        field: str, value: object, pointer: str, priority: int, *,
        decoded_pointer: str | None = None, decoded_occurrence: int | None = None,
        claim_source: dict | None = None,
    ) -> None:
        envelope = pointer.startswith("/headers/")
        source = dict(claim_source) if claim_source is not None else parser._source(pointer, envelope=envelope)
        source["carrier"] = "capture_envelope" if envelope else "body"
        if decoded_pointer is not None:
            source["decoded_pointer"] = decoded_pointer
        if decoded_occurrence is not None:
            source["decoded_occurrence"] = decoded_occurrence
        if field == _TURN_KEY:
            decoded = None
            if isinstance(value, str) and len(value) <= 8192 and not parser._scan_limits(value):
                try:
                    candidate = _REPORTED_JSON.decode(value)
                    if isinstance(candidate, _ReportedObject):
                        decoded = candidate
                except (ValueError, RecursionError):
                    pass
            repeats = Counter(key for key, _ in decoded.members) if decoded is not None else {}
            claims.append({
                "field": field, "literal": value if isinstance(value, str) and len(value) <= 8192 else None,
                "decoded": {key: val for key, val in decoded.items() if repeats[key] == 1}
                if decoded is not None else None,
                "source": source, "disposition": "represented" if decoded is not None else "omitted",
            })
            if decoded is None:
                parser._diagnostic(
                    "invalid_turn_metadata", "Reported turn metadata could not be decoded.", pointer,
                    partial=False, source=source,
                )
                return
            for occurrence, (name, field_value) in enumerate(decoded.members):
                if name in _METADATA_FIELDS:
                    add(name, field_value, pointer, priority, decoded_pointer="/" + name,
                        decoded_occurrence=occurrence if repeats[name] > 1 else None, claim_source=source)
            return

        field_priority[field] = min(priority, field_priority.get(field, priority))
        representable = _usable_label(value)
        claims.append({
            "field": field, "literal": value if representable else None, "source": source,
            "disposition": "represented" if representable else "omitted",
        })
        if representable and value.strip():
            field_claims.setdefault(field, []).append((priority, value))
        else:
            parser._diagnostic(
                "invalid_metadata_label", "Reported metadata label is unavailable.", pointer,
                partial=False, source=source,
            )

    client_metadata = parser.client_metadata
    metadata_claims = parser._stream_metadata_claims
    if isinstance(client_metadata, dict) and not metadata_claims:
        for key, value, occurrence in _reported_members(client_metadata):
            source = parser._source(f"/client_metadata/{_pointer_key(key)}")
            if occurrence is not None:
                source["member_occurrence"] = occurrence
            metadata_claims.append((key, value, source))
    elif client_metadata is not None and not isinstance(client_metadata, dict):
        parser._diagnostic(
            "invalid_client_metadata", "Client metadata must be an object.", "/client_metadata", partial=False,
        )
    for key, value, source in metadata_claims:
        pointer = source["json_pointer"]
        if key == _TURN_KEY:
            add(key, value, pointer, 0, claim_source=source)
        elif key in _METADATA_FIELDS or key in _METADATA_ALIASES:
            add(_METADATA_ALIASES.get(key, key), value, pointer, 1, claim_source=source)
    for key, values in headers.items():
        field = _METADATA_ALIASES.get(key.lower(), key.lower())
        if field not in _METADATA_FIELDS | {_TURN_KEY}:
            continue
        for position, value in enumerate(values):
            add(field, value, f"/headers/{_pointer_key(key)}/{position}", 2)

    reported = {}
    ambiguous_fields = []
    memory = (0, "memory") in field_claims.get("request_kind", [])
    for field, values in sorted(field_claims.items()):
        strongest = field_priority[field]
        candidates = {value for priority, value in values if priority == strongest}
        if not memory or strongest == 0:
            if len(candidates) == 1:
                reported[field] = candidates.pop()
            elif len(candidates) > 1:
                ambiguous_fields.append(field)
        if len({value for _, value in values}) > 1:
            for claim in claims:
                if claim["field"] == field:
                    source = claim["source"]
                    parser._diagnostic(
                        "conflicting_metadata_claim", "Reported labels disagree.", source["json_pointer"],
                        partial=False, source=source,
                    )
    required = {"session_id", "thread_id"}
    if required & set(ambiguous_fields):
        state = "ambiguous"
    elif required <= reported.keys():
        state = "known"
    else:
        state = "unknown"
    return claims, reported, {"state": state, "ambiguous_fields": ambiguous_fields}


def reported_identity_conflicts(claims: list[dict]) -> dict[str, list[dict]]:
    by_field: dict[str, list[dict]] = {}
    for claim in claims:
        field, literal = claim["field"], claim.get("literal")
        if field in _METADATA_FIELDS and _usable_label(literal) and literal.strip():
            by_field.setdefault(field, []).append({"field": field, "literal": literal, "source": claim["source"]})
    return {
        field: candidates for field, candidates in by_field.items()
        if len({claim["literal"] for claim in candidates}) > 1
    }


def interpret(
    capture: CaptureInput, ending: str, body: bytes | None, limits: dict[str, int],
    *, failure_code: str | None = None,
) -> Interpreted:
    metadata = capture.metadata or {}
    parser = ReviewParser(
        capture.phase, metadata.get("content_type", ""), metadata.get("status_code") or 0, limits=limits,
    )
    open_response = ending == "pending" and capture.phase == "response" and not (
        capture.completed_at or capture.cancelled_at
    )
    parser._source_context = {
        "generated": True, "capture_id": capture.capture_id.hex,
        # Only immutable Create-envelope claims are visible before the response ends.
        "input_revision": 1 if open_response else capture.input_revision,
    }
    provider = parser._view["provider"]
    if provider["http_status"] is not None:
        http_source = parser._source("/status_code") | {"carrier": "capture_envelope"}
        provider["sources"]["http_status"] = http_source
        if provider["status"] == "failed":
            provider["sources"]["status"] = http_source
    if failure_code:
        parser._view["status"] = "failed"
        parser._diagnostic(failure_code, "Capture interpretation did not finish.", "", partial=False)
    elif not capture.raw_available:
        parser._view["status"] = "unavailable"
        parser._diagnostic("raw_removed", "Original capture bytes are unavailable.", "", partial=False)
    elif ending != "pending" and capture.body_bytes > MAX_BODY_BYTES:
        parser._limited("phase_byte_limit", "Capture exceeds 262,144 decoded body bytes.", "")
    elif body is not None:
        parser.feed(body)
        parser.finish(transport_ended=ending == "complete")

    claims, reported, identity_state = _claims(metadata.get("headers", {}), parser)
    view = parser.snapshot()
    if conflicts := reported_identity_conflicts(claims):
        view["reported_identity_conflicts"] = conflicts
    view["model_claims"] = []
    if view["model"]:
        view["model_claims"].append({
            "value": view["model"], "source": parser._source("/model") | {"carrier": "body"},
        })
    if _usable_label(metadata.get("model")):
        view["model_claims"].append({
            "value": metadata["model"],
            "source": parser._source("/model", envelope=True) | {"carrier": "capture_envelope"},
        })
    has_selected_content = any(
        item.get("disposition") != "unsupported"
        for item in (*view["items"], *view["context"], *view["tools"])
    )
    view.update({
        "schema_version": SCHEMA_VERSION,
        "parser_version": PARSER_VERSION,
        "mapping_version": MAPPING_VERSION,
        "reported_metadata": claims,
        "reported_identity": reported,
        "reported_identity_state": identity_state,
        "projection": "pending" if has_selected_content else "unavailable",
        "analysis": "pending" if has_selected_content else "unavailable",
    })
    view["source"].update({
        "source_id": capture.source_id,
        "capture_id": capture.capture_id.hex,
        "producer_instance_id": capture.instance_id,
        "phase": capture.phase,
        "reported_phase_id": capture.phase_id,
        "reported_exchange_id": capture.exchange_id,
        "ending": ending,
        "transport_complete": capture.completed_at is not None if ending == "complete" else False,
        "raw_availability": "retained" if capture.raw_available else "removed",
    })
    if not open_response:
        view["source"].update(input_revision=capture.input_revision, body_bytes=capture.body_bytes)
    return Interpreted(
        view,
        location_for(
            capture.source_id, capture.instance_id, capture.exchange_id,
            reported.get("session_id"), reported.get("thread_id"),
        ),
    )
