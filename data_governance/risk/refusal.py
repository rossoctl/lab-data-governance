"""Whether a decision refuses the request: the one test the risk engine and the verdict
service share (#420 review 3, 2).

A rule written from a policy's text asks for ``block``, ``mask``, ``redact``,
``require_approval`` or ``escalate`` (sentry's ``written.ENFORCEMENT_TYPES``). dg carries out
none but the block at the gate, and a gate whose ``deny_on`` is its default ``[block]`` would let
any other through untouched; so when any written rule fired, the gate's verdict is ``block``,
whatever the decision's combined outcome (under a catalogue's ``first_fires`` an earlier
operator rule, even an ``allow``, can decide the record), and the record keeps that outcome.
An operator's rule answers its own outcome.

A rule is written when the decision states its origin so (``rule_origins``: OPA's answer, kept
with the decision, migration 0036), never by its id: an operator's catalogue may name a rule
``org/legacy``. A record that states no origins at all (``NULL``: written before migration 0036,
or by an older pod during a rollout) came from code that told a written rule by its key's prefix,
when an operator's rule could not take one, so it is read that way (#420 review 4, 7,
:func:`recorded_origins`): a rule whose id has the complete format a written rule's id had then
(:func:`legacy_written_id`: ``org/<rule>`` or ``agent/<agent>/<rule>``, the agent bare or
``<namespace>:<name>``, #420 review 5, 9 and #433 review, 8) is written. That fails closed: an
operator's ``org/legacy`` in such a record gates as a block, as it did then; an operator's
``org/platform/retention``, which no written rule could have had, is the operator's. Migration
0037 stores the same reading in the records already there, and 0038 corrects the records #420's
first 0037 read by prefix alone (#433 review, 2). A rule a stated map leaves out is an operator's.

:func:`gate_verdict` is the verdict the gate acts on; :func:`refuses` whether it is a block. The
engine uses :func:`refuses` wherever it decides early on a refusal (a held call's second request
failing, a lower tier the policy cannot answer, the gate's early question), so it never waits
on, or defers, a decision the verdict service would answer as a block.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from sentry.data_rules.rego import ORIGIN_OPERATOR, ORIGIN_WRITTEN

__all__ = [
    "LEGACY_WRITTEN_ID_PATTERN",
    "legacy_written_id",
    "WRITTEN_SOFT_OUTCOMES",
    "legacy_refusal",
    "answered_origins",
    "recorded_origins",
    "written_rule_fired",
    "gate_verdict",
    "refuses",
]

#: The complete format of a written rule's id before rule origins were stated (migration 0036), as
#: the write checks of that code made it: its scope's prefix and the writer's local id,
#: ``[A-Za-z0-9][A-Za-z0-9._-]{0,63}`` (no ``/``), an agent's scope naming the agent in either of
#: the two spellings dg stored (#433 review, 8): bare, ``[A-Za-z0-9][A-Za-z0-9._-]{0,252}``
#: (``agent/qa-bot/R1``, ``data_governance/risk/rules/written.py`` at a2b00cf), or qualified by its
#: Kubernetes namespace, ``<namespace>:<name>`` (``agent/team1:qa-bot/R1``, from 8b03cf3 on, at
#: schema 0035: ``data_governance/risk/rules/agents.py``), neither part holding a ``/`` nor a
#: second ``:``. Each spelling keeps the bound its writer held it to (#433 review 2, 10): a bare name
#: at most 253 characters (a2b00cf), a qualified one at most 185 in all, ``<namespace>:<name>``
#: (sentry's ``MAX_AGENT_NAME`` at b7fb6ab, which the 0035 writer applied to the whole name; the
#: lookahead ``(?=[^/]{1,185}/)``). An id of any other form (``org/platform/retention``,
#: ``agent/a/b/c``) could only be an operator's. A POSIX regular expression, the same in Python and
#: PostgreSQL: migrations 0037 and 0038 hold their own copies (0039 holds 9f0950f's wider one, frozen) (a migration never imports the
#: application), and a test keeps them equal.
LEGACY_WRITTEN_ID_PATTERN = (
    r"^(org/[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
    r"|agent/([A-Za-z0-9][A-Za-z0-9._-]{0,252}"
    r"|(?=[^/]{1,185}/)[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?:[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"/[A-Za-z0-9][A-Za-z0-9._-]{0,63})$"
)
_LEGACY_WRITTEN_ID = re.compile(LEGACY_WRITTEN_ID_PATTERN.replace("$", r"\Z"))


def legacy_written_id(rule_id: Any) -> bool:
    """Whether *rule_id* is a written rule's id in the code that stated no rule origins: what a
    record, or an answer of OPA's previous policy, that states none is read by (module docstring)."""
    return isinstance(rule_id, str) and _LEGACY_WRITTEN_ID.match(rule_id) is not None


def recorded_origins(triggered_rule_ids: Iterable[Any] | None,
                     rule_origins: Mapping[str, Any] | None) -> Mapping[str, Any]:
    """*rule_origins* as stated, or, when the record states none (``None``), each of
    *triggered_rule_ids* by its id's format (:func:`legacy_written_id`; module docstring)."""
    if rule_origins is not None:
        return rule_origins
    return {str(rule): ORIGIN_WRITTEN if legacy_written_id(str(rule)) else ORIGIN_OPERATOR
            for rule in triggered_rule_ids or ()}


def written_rule_fired(triggered_rule_ids: Iterable[Any] | None, rule_origins: Mapping[str, Any] | None) -> bool:
    """Whether any of *triggered_rule_ids* is a written rule by *rule_origins* (:func:`recorded_origins`:
    ``None`` reads each rule by its id's format; a rule a stated map leaves out is an operator's)."""
    origins = recorded_origins(triggered_rule_ids, rule_origins)
    return any(origins.get(str(rule)) == ORIGIN_WRITTEN for rule in triggered_rule_ids or ())


#: The outcomes a rule written from text asks for besides ``block`` (sentry's ``written.ENFORCEMENT_TYPES``).
WRITTEN_SOFT_OUTCOMES = ("mask", "redact", "require_approval", "escalate")


def answered_origins(triggered_rule_ids: Iterable[Any] | None,
                     rule_origins: Mapping[str, Any] | None) -> dict[str, Any]:
    """Each of *triggered_rule_ids*'s origin in an answer that states no ``policy_revision``: the
    origin the answer states for it (*rule_origins*: sentry stated origins before it stated a
    revision, and a stated origin is the compiler's, never guessed over; #433 review, 5), else read
    by its id's format (:func:`legacy_written_id`), as a record stating none is."""
    stated = rule_origins or {}
    return {str(rule): stated[str(rule)] if str(rule) in stated
            else ORIGIN_WRITTEN if legacy_written_id(str(rule)) else ORIGIN_OPERATOR
            for rule in triggered_rule_ids or ()}


def legacy_refusal(enforcement_type: Any, triggered_rule_ids: Iterable[Any] | None,
                   rule_origins: Mapping[str, Any] | None = None) -> bool:
    """Whether an answer that states no ``policy_revision`` (the policy OPA served before it was
    stated: the upgrade window) is a refusal the engine can take as the decision: the gate's verdict
    (:func:`gate_verdict`) is ``block`` by its complete fired-rule list, each rule's origin as
    :func:`answered_origins` reads it. So a literal ``block`` is one, and so is any outcome, an
    operator's ``allow`` under ``first_fires`` included, when a written rule fired (#420 review 5, 8;
    #433 review, 1): exactly as the stored record's verdict reads it. Any other such answer is not
    known to be one."""
    return gate_verdict(enforcement_type, triggered_rule_ids,
                        answered_origins(triggered_rule_ids, rule_origins)) == "block"


def gate_verdict(enforcement_type: str | None, triggered_rule_ids: Iterable[Any] | None,
                 rule_origins: Mapping[str, Any] | None) -> str | None:
    """The verdict the gate acts on for a decision (module docstring): ``block`` when a written
    rule fired, else the decision's own outcome. No outcome (``None``) stays ``None``: the gate
    reads it as unknown."""
    if enforcement_type is None:
        return None
    if written_rule_fired(triggered_rule_ids, rule_origins):
        return "block"
    return enforcement_type


def refuses(decision: Any) -> bool:
    """Whether *decision* (a policy decision: its ``enforcement_type``, ``triggered_rules`` and
    ``rule_origins``) is one the gate refuses: :func:`gate_verdict` is ``block``."""
    return gate_verdict(getattr(decision, "enforcement_type", None), getattr(decision, "triggered_rules", None),
                        getattr(decision, "rule_origins", None)) == "block"
