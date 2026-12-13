"""Exact lookup and native publication for captured tool-history occurrences."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING
from uuid import UUID

from psycopg.types.json import Jsonb

from data_governance import db
from data_governance.json_numbers import canonical_bytes as _canonical_bytes, loads as load_json
from data_governance.processors.interactions.procedure import _hash_payload

from . import publication
from .content_view import value_id
from .native_identity import ExchangeIdentity, native_id

if TYPE_CHECKING:
    from .publication import Participant, Phase, Projection, Snapshot


_EMPTY_REFERENCE_KEY = _hash_payload(_canonical_bytes([]))


@dataclass(frozen=True)
class ToolReport:
    occurrence_id: str
    lookup_key: str
    reference_id: str
    evidence: dict
    content: bytes | None


@dataclass(frozen=True)
class ReportBatch:
    capture_id: UUID
    qualifiers: dict
    reports: tuple[ToolReport, ...]


def lookup_key(trace: str, call_id: str) -> str:
    return native_id("tool-call-lookup", trace, call_id)


def capture_reports(
    source: str, instance: str, trace: str, reporter: Participant, view: dict, phase: Phase, leg: str | None,
) -> ReportBatch:
    items = [("context", item) for item in view["context"]] + [("items", item) for item in view["items"]]
    explicit = sorted({
        (item["reference"]["type"], item["reference"]["id"])
        for _, item in items if item["kind"] == "reference"
        and item["reference"]["type"] in {"item", "response"} and item["reference"]["id"]
    })
    history = defaultdict(set)
    for _, item in items:
        if (item["kind"] == "tool_call" and item["provenance"] == "history"
                and item["provider_item_id"] and item["call_id"]):
            history[item["call_id"]].add(item["provider_item_id"])
    reports = []
    reporter_claims = {
        field: value for field, value in view.get("reported_identity", {}).items()
        if field in {"session_id", "thread_id", "agent_name"}
    }
    reported_by = asdict(reporter) | {"reported_identity": reporter_claims}
    direct_refs = {call_id: sorted(ids) for call_id, ids in history.items()}
    explicit_key = _hash_payload(_canonical_bytes(explicit))
    history_keys = {call_id: _hash_payload(_canonical_bytes(ids)) for call_id, ids in direct_refs.items()}
    for section, item in items:
        is_history = item["kind"] == "tool_call" and item["provenance"] == "history"
        if not is_history and item["kind"] != "tool_output":
            continue
        slot = item["source"].get("output_index")
        occurrence = f"sse:output-index:{slot}" if slot is not None else item["id"]
        occurrence_id = native_id("tool-report-occurrence", source, phase.capture_id.hex, occurrence)
        call_id = item["call_id"]
        key = lookup_key(trace, call_id) if call_id else occurrence_id
        direct = item["provider_item_id"] if is_history else None
        qualifier_key = (_hash_payload(_canonical_bytes([direct])) if direct else history_keys.get(call_id, _EMPTY_REFERENCE_KEY))
        reference_id = native_id("tool-report-reference", key, explicit_key, qualifier_key)
        target = publication._proposal_target(source, instance, item["tool"], {}) if is_history else None
        value = item["input" if is_history else "output"]
        evidence = publication._item_evidence(view, item, leg) | {
            "capture_phase": phase.phase, "order": item["order"],
            "call_id": call_id, "provider_item_id": item["provider_item_id"],
            "reporter": reported_by, "native_leg": "request" if is_history else "response",
            "direct_item_reference": direct,
            "reported_tool": item["tool"] if is_history else None,
            "reported_target": asdict(target) if target else None,
            "value_source": value.get("source"),
            "value_availability": value.get("availability", "unavailable"),
        }
        content = {}
        if evidence["value_availability"] == "supplied":
            field = "input/literal" if is_history else "output"
            if not is_history or value["literal"] is not None:
                evidence["value_id"] = value_id(section, item["id"], field)
            selected = {field: value[field] for field in ("format", "literal", "value")} if is_history else value["literal"]
            if publication._jsonb_representable(selected):
                content["input" if is_history else "output"] = selected
            else:
                evidence["value_availability"] = "native_json_unrepresentable"
        if error := item.get("tool_error"):
            evidence["error_source"] = error["source"]
            evidence["error_value_id"] = value_id(section, item["id"], "tool_error")
            if publication._jsonb_representable(error["value"]):
                content["error"] = error["value"]
            else:
                evidence["error_availability"] = "native_json_unrepresentable"
        evidence["variant_hashes"] = {kind: _hash_payload(_canonical_bytes(value)) for kind, value in content.items()}
        reports.append(ToolReport(occurrence_id, key, reference_id, evidence, _canonical_bytes(content) if content else None))
    return ReportBatch(phase.capture_id, {"explicit": explicit, "history": direct_refs}, tuple(reports))


def origin_keys(tx: db.Transaction, owner: str) -> set[str]:
    return {
        key for (key,) in tx.fetch_all(
            """
            SELECT evidence ->> 'lookup_key' FROM capture_publications
            WHERE owner_interaction_id = %s AND kind = 'tool' AND evidence ->> 'provenance' = 'proposed'
              AND NOT (evidence ? 'withdrawn')
            """,
            (owner,),
        ) if key
    }


def _replace_reports(tx: db.Transaction, prepared: Snapshot, projection: Projection) -> set[str]:
    owner = prepared.interaction_id
    old = tx.fetch_all(
        """
        SELECT occurrence_id, lookup_key, evidence -> 'source' ->> 'capture_id'
        FROM capture_tool_reports WHERE owner_interaction_id = %s AND active
        """,
        (owner,),
    )
    reports = [report for batch in projection.tool_reports for report in batch.reports]
    retained = {report.occurrence_id for report in reports}
    removed_captures = {phase.capture_id.hex for phase in prepared.phases if not phase.raw_available}
    expired = [occurrence for occurrence, _, capture in old if capture in removed_captures]
    if expired:
        tx.execute(
            """
            UPDATE capture_tool_reports
            SET evidence = jsonb_set(evidence, '{raw_availability}', '"removed"')
            WHERE occurrence_id = ANY(%s)
            """,
            (expired,),
        )
    retracted = [occurrence for occurrence, _, _ in old if occurrence not in retained and occurrence not in expired]
    if retracted:
        tx.execute(
            """
            UPDATE capture_tool_reports SET active = false, interaction_id = NULL, content = NULL
            WHERE occurrence_id = ANY(%s)
            """,
            (retracted,),
        )
    batches = [batch for batch in projection.tool_reports if batch.reports]
    retained_context = [batch.capture_id for batch in batches] + [UUID(capture) for capture in removed_captures]
    tx.execute(
        "DELETE FROM capture_tool_report_context WHERE owner_interaction_id = %s AND NOT (capture_id = ANY(%s::uuid[]))",
        (owner, retained_context),
    )
    if reports:
        publication._publish_participant(tx, prepared.exchange.source_id, projection.caller)
        tx.execute_many(
            """
            INSERT INTO capture_tool_report_context (capture_id, owner_interaction_id, qualifiers)
            VALUES (%s, %s, %s)
            ON CONFLICT (capture_id) DO UPDATE SET qualifiers = EXCLUDED.qualifiers
            """,
            ((batch.capture_id, owner, Jsonb(batch.qualifiers)) for batch in batches),
        )
        tx.execute_many(
            """
            INSERT INTO capture_tool_reports (occurrence_id, owner_interaction_id, lookup_key, reference_id, evidence, content)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (occurrence_id) DO UPDATE SET lookup_key = EXCLUDED.lookup_key,
                reference_id = EXCLUDED.reference_id, evidence = EXCLUDED.evidence, content = EXCLUDED.content,
                active = true
            """,
            (
                (report.occurrence_id, owner, report.lookup_key, report.reference_id, Jsonb(report.evidence), report.content)
                for report in reports
            ),
        )
    return {key for _, key, _ in old} | {report.lookup_key for report in reports}


def _report_item_group(evidence: dict) -> tuple[str | None, str, str | None, str | None]:
    source = evidence["source"]
    pointer = source["json_pointer"]
    kind = "tool_call" if evidence["native_leg"] == "request" else "tool_output"
    if evidence["capture_phase"] == "request":
        section = "items"
    elif pointer.startswith(("/instructions/", "/response/instructions/")):
        section = "context"
    elif kind == "tool_output" and (
        pointer == "/item" or pointer.startswith(("/output/", "/response/output/"))
    ):
        section = "items"
    else:
        section = None
    return section, kind, evidence["call_id"], evidence["provider_item_id"]


def _reporting_leg_values(tx: db.Transaction, owners: set[str], occurrences: set[str]) -> dict[str, dict]:
    """Recover selected values only from a provable correspondence to the reporting leg."""
    if not occurrences:
        return {}
    # Include every occurrence from a reporting phase. Projection strips
    # item order and may omit unrepresentable items, but preserves relative
    # order within a complete identity group.
    reports = defaultdict(list)
    uncertain = set()
    for occurrence, owner, evidence in tx.fetch_all(
        """
        SELECT occurrence_id, owner_interaction_id, evidence FROM capture_tool_reports
        WHERE active AND owner_interaction_id = ANY(%s)
        """,
        (sorted(owners),),
    ):
        if any(evidence.get(field) == "native_json_unrepresentable"
               for field in ("value_availability", "error_availability")):
            # The reporting projection necessarily omitted this entire item.
            continue
        group = _report_item_group(evidence)
        source = evidence["source"]
        phase = owner, source["capture_id"], source["input_revision"]
        if group[0] is None:
            uncertain.add((phase, group[1:]))
        else:
            reports[phase, group].append((occurrence, evidence))

    recovered = {}
    for owner, capture, revision, content in tx.fetch_all(
        """
        SELECT p.interaction_id, phase.facts->>'capture_id',
               (phase.facts->>'input_revision')::bigint, payload.content::text
        FROM capture_publications p
        JOIN interaction_legs leg USING (interaction_id)
        JOIN interaction_payloads payload ON payload.content_hash = leg.payload_hash
        CROSS JOIN LATERAL jsonb_each(p.evidence->'phases') phase(name, facts)
        WHERE p.interaction_id = ANY(%s) AND p.kind = 'llm' AND NOT (p.evidence ? 'retracted')
          AND phase.name = leg.leg_type::text AND phase.facts->>'projection' = 'available'
        """,
        (sorted(owners),),
    ):
        groups = defaultdict(list)
        for section, items in load_json(content).items():
            if section not in {"items", "context"}:
                continue
            for item in items:
                if item["kind"] in {"tool_call", "tool_output"}:
                    group = section, item["kind"], item["call_id"], item["provider_item_id"]
                    groups[group].append(item)
        for group, items in groups.items():
            phase = owner, capture, revision
            if (phase, group[1:]) in uncertain:
                continue
            represented = reports.get((phase, group), [])
            orders = {evidence["order"] for _, evidence in represented}
            if len(represented) != len(items) or len(orders) != len(items):
                continue
            ordered = sorted(represented, key=lambda report: report[1]["order"])
            for (occurrence, evidence), item in zip(ordered, items, strict=True):
                if occurrence not in occurrences:
                    continue
                if item["kind"] == "tool_call":
                    selected = {"input": item["input"]}
                else:
                    selected = {"output": item["output"]["literal"]}
                    if "tool_error" in item:
                        selected["error"] = item["tool_error"]
                recovered[occurrence] = {
                    field: selected[field] for field in evidence["variant_hashes"] if field in selected
                }
    return recovered


def retain_published_variants(tx: db.Transaction, keys: set[str]) -> None:
    """Recover native values from the current legs for reports cleaned by older workers."""
    if not keys:
        return
    legacy = tx.fetch_all(
        """
        SELECT occurrence_id, interaction_id, owner_interaction_id, evidence -> 'variant_hashes'
        FROM capture_tool_reports
        WHERE lookup_key = ANY(%s) AND active AND content IS NULL
          AND evidence->>'raw_availability' = 'removed' AND evidence -> 'variant_hashes' <> '{}'::jsonb
        """,
        (sorted(keys),),
    )
    if not legacy:
        return
    variants: dict[str, dict[tuple[str, str], object]] = defaultdict(dict)
    for interaction, leg, text in tx.fetch_all(
        """
        SELECT l.interaction_id, l.leg_type, payload.content::text
        FROM interaction_legs l JOIN interaction_payloads payload ON payload.content_hash = l.payload_hash
        WHERE l.interaction_id = ANY(%s)
        """,
        (sorted({interaction for _, interaction, _, _ in legacy if interaction is not None}),),
    ):
        payload = load_json(text)
        if leg == "request":
            values = {"input": payload.get("inputs", [])}
            if "proposed" in payload:
                values["input"].append(payload["proposed"])
            elif "format" in payload:
                values["input"].append(payload)
        else:
            values = {"output": payload.get("outputs", []), "error": payload.get("errors", [])}
        for field, items in values.items():
            for item in items:
                variants[interaction][field, _hash_payload(_canonical_bytes(item))] = item

    recovered = {}
    pending = {}
    for occurrence, interaction, owner, hashes in legacy:
        known = variants[interaction]
        content = {field: known[field, hashed] for field, hashed in hashes.items() if (field, hashed) in known}
        recovered[occurrence] = content
        if content.keys() != hashes.keys():
            pending[occurrence] = owner

    # JSONB can change the spelling of numbers, making their wire hashes
    # unverifiable. The reporting leg can independently identify the value.
    for occurrence, values in _reporting_leg_values(tx, set(pending.values()), set(pending)).items():
        recovered[occurrence] = values | recovered[occurrence]
    if values := [(_canonical_bytes(content), occurrence) for occurrence, content in recovered.items() if content]:
        tx.execute_many("UPDATE capture_tool_reports SET content = %s WHERE occurrence_id = %s", values)


@dataclass(frozen=True)
class Origin:
    id: str
    evidence: dict
    available: bool = True

    @property
    def capture_id(self) -> UUID:
        return UUID(self.evidence["proposal"]["source"]["capture_id"])

    def matches(self, kind: str, value: str) -> bool:
        field = "provider_item_id" if kind == "item" else "provider_response_id"
        return self.evidence["proposal"].get(field) == value


@dataclass(frozen=True)
class Occurrence:
    id: str
    reference_id: str
    owner: str
    interaction: str | None
    evidence: dict
    content: bytes | None
    instance: str
    exchange: str
    trace: str

    @property
    def capture_id(self) -> UUID:
        return UUID(self.evidence["source"]["capture_id"])


def _resolution(
    reference: str, reports: list[Occurrence], origins: list[Origin], context: dict, previous: dict,
) -> dict:
    evidence = reports[0].evidence
    explicit = context["explicit"]
    direct = evidence["direct_item_reference"]
    history = [direct] if direct else context["history"].get(evidence["call_id"], [])
    matching_history = [
        origin for origin in origins if any(origin.matches("item", item_id) for item_id in history)
    ]
    consistent = not history or bool(matching_history)
    if matching_history:
        origins = matching_history
    # Envelope references can narrow a set of candidates when corroborated.
    # Unlike the directly bound history item, they can also refer to other
    # items in the same envelope and need not match this report's origin.
    if consistent and len(origins) > 1:
        qualifiers = [
            {origin.id for origin in origins if any(
                kind == axis and origin.matches(axis, value) for kind, value in explicit
            )}
            for axis in ("item", "response")
        ]
        corroborated = [candidates for candidates in qualifiers if candidates]
        if corroborated:
            intersection = set.intersection(*corroborated)
            consistent = bool(intersection)
            allowed = intersection or set.union(*corroborated)
            origins = [origin for origin in origins if origin.id in allowed]
    candidates = [origin.id for origin in origins]
    if consistent and len(origins) == 1:
        origin, = origins
        already_matched = previous.get("canonical_interaction_id") == origin.id and any(
            report.interaction == origin.id for report in reports
        )
        available = origin.available and any(report.evidence["raw_availability"] == "retained" for report in reports)
        # Retained qualifiers still carry known conflicts. A newly resolved
        # association needs available evidence, or a matching published association.
        status, canonical = ("resolved", origin.id) if already_matched or available else ("unavailable", reference)
    else:
        status, canonical = ("ambiguous" if candidates else "unresolved"), reference
    return {"status": status, "canonical_interaction_id": canonical, "candidate_interaction_ids": candidates}


def _variant_payload(reports: list[Occurrence], fields: dict[str, str]) -> tuple[str, bytes] | None:
    variants = {field: {} for field in fields}
    hashes = {field: set() for field in fields}
    for report in reports:
        if not report.content:
            continue
        for field, value in load_json(report.content).items():
            if field in variants and (digest := report.evidence["variant_hashes"][field]) not in hashes[field]:
                variants[field].setdefault(_canonical_bytes(value), value)
                hashes[field].add(digest)
    value = {
        fields[field]: [values[key] for key in sorted(values)]
        for field, values in variants.items() if values
    }
    if not value:
        return None
    canonical = _canonical_bytes(value)
    return _hash_payload(canonical), canonical


def _publish_reported(tx: db.Transaction, source: str, reference: str, reports: list[Occurrence]) -> None:
    # A grouped reference keeps its original instance's Unknown caller when a
    # compatible reporter in another producer lifetime supplies more evidence.
    instance, trace = tx.fetch_one(
        "SELECT instance_id, trace_id FROM capture_publications WHERE interaction_id = %s",
        (reference,),
    )
    caller = publication._participant(
        "agent", "Unknown agent", {"assurance": "unknown", "reason": "unknown_original_caller"},
        "unknown", source, instance, "agent",
    )
    known = {
        candidate["id"]: candidate for report in reports
        if (candidate := report.evidence["reported_target"]) and candidate["evidence"]["assurance"] == "reported"
    }
    target = publication.Participant(**next(iter(known.values()))) if len(known) == 1 else publication._proposal_target(
        source, instance, {}, {},
    )
    publication.write_interaction(tx, source, reference, trace, caller, target, "Tool report")
    if any(report.evidence["native_leg"] == "request" for report in reports):
        publication.write_leg(tx, reference, "request", "tool_call_arguments", _variant_payload(reports, {"input": "inputs"}))
    else:
        publication.remove_leg(tx, reference, "request")
    _publish_return(tx, reference, reports)
    publication.refresh_analysis(tx, trace, reference)


def _publish_return(tx: db.Transaction, interaction_id: str, reports: list[Occurrence]) -> bool:
    payload = _variant_payload(reports, {"output": "outputs", "error": "errors"})
    if payload is not None:
        # A sourced tool error is a report. Conflicting output claims do not
        # establish one observed runtime result for the leg.
        publication.write_leg(tx, interaction_id, "response", "tool_call_result", payload)
        return True
    return publication.remove_leg(tx, interaction_id, "response")


def _publish_request(tx: db.Transaction, origin: Origin, reports: list[Occurrence]) -> None:
    # The proposal payload remains authoritative for its captured input.
    # History reports contribute variants alongside it when present.
    variants = _variant_payload(reports, {"input": "inputs"})
    canonical = origin.evidence.get("proposal_payload_hash")
    if variants is None:
        if canonical is None:
            publication.remove_leg(tx, origin.id, "request")
            return
        tx.execute(
            """
            UPDATE interaction_legs SET payload_hash = %s
            WHERE interaction_id = %s AND leg_type = 'request' AND payload_hash IS DISTINCT FROM %s
            """,
            (canonical, origin.id, canonical),
        )
        return
    value = load_json(variants[1])
    if canonical:
        proposed, = tx.fetch_one("SELECT content::text FROM interaction_payloads WHERE content_hash = %s", (canonical,))
        proposal = load_json(proposed)
        value["proposed"] = proposal
        value["inputs"] = [item for item in value["inputs"] if _canonical_bytes(item) != _canonical_bytes(proposal)]
        if not value["inputs"]:
            tx.execute(
                "UPDATE interaction_legs SET payload_hash = %s WHERE interaction_id = %s AND leg_type = 'request'",
                (canonical, origin.id),
            )
            return
    payload = _canonical_bytes(value)
    publication.write_leg(tx, origin.id, "request", "tool_call_arguments", (_hash_payload(payload), payload))


def _record_resolution(tx: db.Transaction, reference: str) -> None:
    tx.execute(
        """
        INSERT INTO capture_tool_resolution_history (reference_id, publication_revision, resolution)
        SELECT p.interaction_id, p.revision, p.evidence -> 'resolution'
        FROM capture_publications p WHERE p.interaction_id = %s
          AND p.evidence -> 'resolution' IS DISTINCT FROM (
            SELECT h.resolution FROM capture_tool_resolution_history h
            WHERE h.reference_id = p.interaction_id ORDER BY h.publication_revision DESC LIMIT 1
          )
        ON CONFLICT DO NOTHING
        """,
        (reference,),
    )


def _link_occurrences(tx: db.Transaction, reference: str) -> None:
    tx.execute(
        """
        INSERT INTO capture_tool_report_references (reference_id, occurrence_id)
        SELECT reference_id, occurrence_id FROM capture_tool_reports WHERE reference_id = %s AND active
        ON CONFLICT DO NOTHING
        """,
        (reference,),
    )


def _resolve_key(tx: db.Transaction, source: str, key: str) -> list[str]:
    withdrawn = []
    origins = [Origin(*row) for row in tx.fetch_all(
        """
        SELECT interaction_id, evidence FROM capture_publications
        WHERE kind = 'tool' AND evidence ->> 'provenance' = 'proposed' AND evidence ->> 'lookup_key' = %s
          AND NOT (evidence ? 'withdrawn')
        ORDER BY interaction_id
        """,
        (key,),
    )]
    groups: dict[str, list[Occurrence]] = defaultdict(list)
    for row in tx.fetch_all(
        """
        SELECT r.occurrence_id, r.reference_id, r.owner_interaction_id, r.interaction_id, r.evidence, r.content,
               p.instance_id, p.exchange_id, p.trace_id
        FROM capture_tool_reports r JOIN capture_publications p ON p.interaction_id = r.owner_interaction_id
        LEFT JOIN capture_publications reference ON reference.interaction_id = r.reference_id
        LEFT JOIN capture_inputs capture ON capture.capture_id = (r.evidence #>> '{source,capture_id}')::uuid
        WHERE r.lookup_key = %s AND r.active
        ORDER BY r.reference_id, (p.interaction_id IS DISTINCT FROM reference.owner_interaction_id),
                 capture.created_at, r.occurrence_id
        """,
        (key,),
    ):
        occurrence = Occurrence(*row)
        groups[occurrence.reference_id].append(occurrence)
    # Raw lifecycle changes lock capture inputs independently of native
    # publication. Fence the current availability of related inputs to commit.
    captures = {origin.capture_id for origin in origins} | {
        report.capture_id for reports in groups.values() for report in reports
    }
    available = dict(tx.fetch_all(
        """
        SELECT capture_id, raw_available FROM capture_inputs
        WHERE capture_id = ANY(%s::uuid[]) ORDER BY capture_id FOR SHARE
        """,
        (sorted(captures),),
    )) if captures else {}
    origins = [
        replace(origin, available=available.get(origin.capture_id, False)
                and origin.evidence["proposal"]["raw_availability"] == "retained")
        for origin in origins
    ]
    groups = {
        reference: [
            report if available.get(report.capture_id, False)
            else replace(report, evidence=report.evidence | {"raw_availability": "removed"})
            for report in reports
        ]
        for reference, reports in groups.items()
    }
    context_ids = {reports[0].capture_id for reports in groups.values()}
    contexts = dict(tx.fetch_all(
        "SELECT capture_id, qualifiers FROM capture_tool_report_context WHERE capture_id = ANY(%s::uuid[])",
        (list(context_ids),),
    )) if context_ids else {}
    previous = dict(tx.fetch_all(
        """
        SELECT interaction_id, evidence -> 'resolution'
        FROM capture_publications
        WHERE kind = 'tool' AND evidence ->> 'provenance' = 'reported' AND evidence ->> 'lookup_key' = %s
        """,
        (key,),
    ))
    removed_origins = {origin.id for origin in origins if not origin.available}
    available_groups = {
        reference for reference, reports in groups.items()
        if any(report.evidence["raw_availability"] == "retained" for report in reports)
    }
    resolutions = {
        reference: _resolution(reference, reports, origins, contexts[reports[0].capture_id], previous.get(reference, {}))
        for reference, reports in groups.items()
    }
    unqualified = native_id("tool-report-reference", key, _EMPTY_REFERENCE_KEY, _EMPTY_REFERENCE_KEY)
    base = resolutions.get(unqualified)
    if base and removed_origins.isdisjoint(base["candidate_interaction_ids"]):
        compatible = [
            resolution for reference, resolution in resolutions.items()
            if reference != unqualified
            and base["status"] in {"unresolved", "ambiguous"}
            and base["status"] == resolution["status"]
            and base["candidate_interaction_ids"] == resolution["candidate_interaction_ids"]
            and ({reference, unqualified} <= available_groups
                 or previous.get(reference, {}).get("canonical_interaction_id") == unqualified)
        ]
        if len(compatible) == 1:
            compatible[0]["canonical_interaction_id"] = unqualified
    matched: dict[str, list[Occurrence]] = defaultdict(list)
    for reference, resolution in resolutions.items():
        reports = groups[reference]
        first = reports[0]
        canonical = resolution["canonical_interaction_id"]
        evidence = {
            "mapping_version": publication.MAPPING_VERSION, "lookup_key": key, "provenance": "reported",
            "resolution": resolution, "execution": "unknown", "delivery": "unknown",
            "tool_verdict": "unknown", "duration_seconds": None,
        }
        publication.write_publication(
            tx, ExchangeIdentity(source_id=source, instance_id=first.instance, exchange_id=first.exchange),
            reference, first.trace, evidence,
            kind="tool", owner_interaction_id=first.owner,
        )
        _record_resolution(tx, reference)
        _link_occurrences(tx, reference)
        tx.execute(
            "UPDATE capture_tool_reports SET interaction_id = %s WHERE reference_id = %s AND active",
            (canonical, reference),
        )
        if canonical != reference and publication.retract_native(tx, reference):
            withdrawn.append(reference)
        if canonical:
            matched[canonical].extend(reports)
    for reference, resolution in resolutions.items():
        if resolution["canonical_interaction_id"] == reference:
            _publish_reported(tx, source, reference, matched[reference])
    unavailable = Jsonb({"status": "unavailable", "canonical_interaction_id": None, "candidate_interaction_ids": []})
    old = tx.fetch_all(
        """
        UPDATE capture_publications SET revision = revision + 1,
            evidence = jsonb_set(evidence, '{resolution}', %s)
        WHERE kind = 'tool' AND evidence ->> 'provenance' = 'reported' AND evidence ->> 'lookup_key' = %s
          AND NOT (interaction_id = ANY(%s::text[])) AND evidence -> 'resolution' IS DISTINCT FROM %s
        RETURNING interaction_id
        """,
        (unavailable, key, list(groups), unavailable),
    )
    for (reference,) in old:
        _record_resolution(tx, reference)
        if publication.retract_native(tx, reference):
            withdrawn.append(reference)
    previously_matched = {resolution["canonical_interaction_id"] for resolution in previous.values()}
    for origin in origins:
        if origin.available or origin.id in matched or origin.id in previously_matched:
            reports = matched[origin.id]
            _publish_request(tx, origin, reports)
            _publish_return(tx, origin.id, reports)
            # Evidence changes can affect analysis while the values remain equal.
            trace, = tx.fetch_one(
                "UPDATE capture_publications SET revision = revision + 1 WHERE interaction_id = %s RETURNING trace_id",
                (origin.id,),
            )
            publication.refresh_analysis(tx, trace, origin.id)
    return withdrawn


def retract(tx: db.Transaction, source: str, owner: str) -> list[str]:
    keys = origin_keys(tx, owner)
    retain_published_variants(tx, keys)
    proposals = tx.fetch_all(
        """
        UPDATE capture_publications SET revision = revision + 1, evidence = evidence || '{"withdrawn":true}'
        WHERE owner_interaction_id = %s AND source_id = %s AND kind = 'tool'
          AND evidence ->> 'provenance' = 'proposed' AND NOT (evidence ? 'withdrawn')
        RETURNING interaction_id
        """,
        (owner, source),
    )
    withdrawn = [interaction for (interaction,) in proposals if publication.retract_native(tx, interaction)]
    reports = tx.fetch_all(
        """
        UPDATE capture_tool_reports SET active = false, interaction_id = NULL, content = NULL
        WHERE owner_interaction_id = %s AND active
        RETURNING lookup_key
        """,
        (owner,),
    )
    report_keys = {key for (key,) in reports}
    retain_published_variants(tx, report_keys - keys)
    for key in sorted(keys | report_keys):
        withdrawn.extend(_resolve_key(tx, source, key))
    return withdrawn


def publish(tx: db.Transaction, prepared: Snapshot, projection: Projection, previous_origins: set[str]) -> None:
    # The caller holds native publication coordination and both old/new group
    # locks. Correlation is resolved from committed contributions and this
    # transaction's writes, without a separately prepared dependency snapshot.
    pending = _replace_reports(tx, prepared, projection) | previous_origins | origin_keys(tx, prepared.interaction_id)
    retain_published_variants(tx, pending - previous_origins)
    for key in sorted(pending):
        _resolve_key(tx, prepared.exchange.source_id, key)
