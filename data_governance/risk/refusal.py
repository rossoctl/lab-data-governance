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
``org/legacy``. A rule whose origin is not recorded (a row written before migration 0036) is an
operator's.

:func:`gate_verdict` is the verdict the gate acts on; :func:`refuses` whether it is a block. The
engine uses :func:`refuses` wherever it decides early on a refusal (a held call's second request
failing, a lower tier the policy cannot answer, the gate's early question), so it never waits
on, or defers, a decision the verdict service would answer as a block.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from sentry.data_rules.rego import ORIGIN_WRITTEN

__all__ = ["written_rule_fired", "gate_verdict", "refuses"]


def written_rule_fired(triggered_rule_ids: Iterable[Any] | None, rule_origins: Mapping[str, Any] | None) -> bool:
    """Whether any of *triggered_rule_ids* is a written rule by *rule_origins* (``None`` or a
    rule not named: an operator's)."""
    origins = rule_origins or {}
    return any(origins.get(str(rule)) == ORIGIN_WRITTEN for rule in triggered_rule_ids or ())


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
