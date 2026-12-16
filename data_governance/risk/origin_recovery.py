"""Find, and on the operator's word reclassify, the written rules the intermediate #433 builds
``e53f09a`` and ``9f0950f`` may have recorded as an operator's (#433 review 2, 1; overnight r1, 2).

That build's migration 0037 filled each record written before 0036 by a format of a written
rule's id that lacked the namespace-qualified agent spelling: it read a 0035 written rule
``agent/<namespace>:<name>/<rule>`` (``agent/team1:qa-bot/R1``) as ``operator``. Alembic does not
run a stamped revision again, and 0038 changes no ``operator`` origin, so a database that ran that
build keeps the misreading: the verdict service answers such a rule's stored ``mask`` as the
operator's, without the gate's block nor its quotation. A database that ran that build is outside
the supported upgrade set (docs/policy-text-rules.md, "Upgrading"); this module identifies one and
gives its recovery, and guesses nothing on its own.

No marker tells that build's fill from an origin OPA stated: its 0037 wrote the same shape. The
evidence is the rule itself (:data:`SUSPECT`): a record's origin ``operator`` for one of its fired
rules (``triggered_rule_ids``) whose id has the namespace-qualified written format (the historical
format, ``data_governance.risk.refusal.LEGACY_WRITTEN_ID_PATTERN``, with a ``:``, which only its
qualified agent spelling holds), and a sentence stored for that rule (``rule_sentences``, migration
0035), which OPA answered for a rule written from text. An operator's catalogue rule with such an id
and a sentence of its own would be counted too: hence the operator's explicit confirmation.

The build ``9f0950f`` (overnight r1, 2) lost the other way: its 0038 made ``operator`` every ``written``
origin on an id outside its written format, one OPA stated included (``X1``, an operator's catalogue rule
that stated ``rule_origin: "written"``, which sentry refuses from the build after this one on). The decision
cache (``interaction_policy_decisions``) keeps what OPA stated (no migration changed it): a record's
``operator`` origin for a fired rule that the interaction's latest cached decision at or before the record
states ``written`` is a suspect too, whatever its id.

A weaker set (:data:`POSSIBLE`; #433 review 2, gap 2; overnight r1, 2), never a suspect one: the same origin
``operator`` for a fired rule with the qualified written format but no sentence stored for it (a record
written before 0035 kept no sentences), or for a fired rule whose id has no written format at all but a
sentence stored for it (what ``9f0950f``'s 0038 left of a stated ``written`` whose rule carried a sentence:
a rule written from text always has one, an operator's catalogue rule only with a ``source_text`` of its
own). Either may be a written rule, but an operator's catalogue rule with that id and sentence looks the
same: possible, unconfirmed, and only reclassified when the operator asks for it too. ``9f0950f``'s loss of
a rule with no sentence and no cached decision leaves no evidence at all (docs/policy-text-rules.md).

Neither set counts an origin OPA itself stated ``operator`` (overnight r1, 3): one the interaction's latest
cached decision at or before the record states ``operator`` for the rule. A record written from 0036 on
holds what OPA stated, and the decision it came from is cached unless it could not be (a held call's partial
answer, two revisions, an answer from a policy compiled before origins): a clean installation's operator
rule with such an id is then never counted. One whose decision was not cached is still counted as possible,
indistinguishable from a misclassified one: records store no revision of the policy that answered, and an
operator's catalogue rule with such an id (and, outside the written format, a ``source_text``) looks the
same. ``--include-possible`` must only be used once the operator has checked that none is theirs.

Run in dg's API pod (it holds ``DATABASE_URL``)::

    python -m data_governance.risk.origin_recovery check
    python -m data_governance.risk.origin_recovery reclassify --yes

    python -m data_governance.risk.origin_recovery reclassify --yes --include-possible

``check`` prints ``MISCLASSIFIED_WRITTEN_SUSPECTS=<count>`` (records holding a suspect origin) and
``MISCLASSIFIED_WRITTEN_POSSIBLE=<count>`` (records holding a possible one), and changes nothing.
``reclassify`` without ``--yes`` prints the counts and changes nothing (exit 2); with ``--yes`` it
makes each suspect origin ``written`` (and each possible one too, with ``--include-possible``), every
other origin kept, in batches by ``seq`` (each its own
transaction, up to the highest ``seq`` when it starts, as 0037 does), and prints the count of
records changed. A run cut short is safe to run again. The decision cache was never filled by 0037
and is not touched.
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from data_governance.risk.refusal import LEGACY_WRITTEN_ID_PATTERN

__all__ = ["BATCH_SIZE", "POSSIBLE", "SUSPECT", "count_possible", "count_suspects", "main", "reclassify"]

#: Records changed per statement (per transaction) by :func:`reclassify`.
BATCH_SIZE = 1000


def _fired_operator(origin: str) -> str:
    """An origin ``operator`` (*origin*, its text) for a fired rule ``o.rule`` of record ``r``."""
    return f"{origin} = 'operator' AND o.rule = ANY(r.triggered_rule_ids)"


# The rule's id has the qualified written format (the historical one, with a ':', which only its qualified agent
# spelling holds), or none of the formats a written rule's id ever had.
_QUALIFIED_FORMAT = "strpos(o.rule, ':') > 0 AND o.rule ~ %(pattern)s"
_OUTSIDE_FORMAT = "o.rule !~ %(pattern)s"

# A sentence stored for the rule (rule_sentences, migration 0035), or none.
_SENTENCE = "coalesce(r.rule_sentences ->> o.rule, '') <> ''"
_NO_SENTENCE = "coalesce(r.rule_sentences ->> o.rule, '') = ''"

# The origin OPA stated for the rule in the interaction's latest cached decision (interaction_policy_decisions)
# made at or before the record, one stating origins (0036 on; no migration ever changed the cache): NULL when
# there is none, or it states nothing for the rule (overnight r1, 2).
_STATED = (
    "(SELECT d.rule_origins ->> o.rule FROM interaction_policy_decisions d WHERE d.interaction_id = r.interaction_id "
    "AND d.rule_origins IS NOT NULL AND d.evaluated_at <= r.computed_at ORDER BY d.evaluated_at DESC, d.version DESC "
    "LIMIT 1)"
)


def _suspect(origin: str) -> str:
    """The test of one origin ``o.rule``/*origin* (its text) of record ``r`` (module docstring)."""
    return (
        f"{_fired_operator(origin)} AND coalesce({_STATED}, '') <> 'operator' AND (({_QUALIFIED_FORMAT} AND {_SENTENCE}) "
        f"OR coalesce({_STATED}, '') = 'written')"
    )


def _possible(origin: str) -> str:
    """The weaker test (module docstring): a qualified written-format id with no sentence stored, or an id outside
    every written format with one, no cached decision stating the rule's origin; never a suspect one."""
    return (
        f"{_fired_operator(origin)} AND {_STATED} IS NULL "
        f"AND (({_QUALIFIED_FORMAT} AND {_NO_SENTENCE}) OR ({_OUTSIDE_FORMAT} AND {_SENTENCE}))"
    )


def _either(origin: str) -> str:
    """A suspect or a possible origin: what ``reclassify --include-possible`` changes."""
    return f"(({_suspect(origin)}) OR ({_possible(origin)}))"


#: A suspect origin of record ``r`` (module docstring), ``o`` one of ``jsonb_each_text(r.rule_origins)``.
SUSPECT = _suspect("o.origin")

#: A possible, unconfirmed origin of record ``r`` (module docstring; #433 review 2, gap 2; overnight r1, 2).
POSSIBLE = _possible("o.origin")


def _holds(test: str) -> str:
    return (
        "r.rule_origins IS NOT NULL AND EXISTS (SELECT 1 FROM jsonb_each_text(r.rule_origins) AS o(rule, origin) "
        "WHERE " + test + ")"
    )


def _count(test: str) -> str:
    return "SELECT count(*) FROM interaction_risk_records r WHERE " + _holds(test)


_UPTO = "SELECT max(seq) FROM interaction_risk_records"


def _batch(include_possible: bool) -> str:
    """One batch of :func:`reclassify`: the suspect origins, and the possible ones too when *include_possible*."""
    test = _either if include_possible else _suspect
    return (
        "WITH batch AS ("
        "  SELECT seq FROM interaction_risk_records WHERE seq > %(after)s AND seq <= %(upto)s ORDER BY seq "
        "  LIMIT %(size)s"
        "), changed AS ("
        "  UPDATE interaction_risk_records r SET rule_origins = (SELECT jsonb_object_agg(o.rule, CASE WHEN "
        + test("o.origin #>> '{}'") + " THEN '\"written\"'::jsonb ELSE o.origin END) "
        "  FROM jsonb_each(r.rule_origins) AS o(rule, origin)) "
        "  FROM batch WHERE r.seq = batch.seq AND " + _holds(test("o.origin")) + " RETURNING 1"
        ") SELECT max(seq), count(*), (SELECT count(*) FROM changed) FROM batch"
    )


def _params(**extra: Any) -> dict[str, Any]:
    return {"pattern": LEGACY_WRITTEN_ID_PATTERN} | extra


def count_suspects(conn: Any) -> int:
    """The records holding a suspect origin (module docstring); *conn* a psycopg connection."""
    return conn.execute(_count(SUSPECT), _params()).fetchone()[0]


def count_possible(conn: Any) -> int:
    """The records holding a possible, unconfirmed origin (module docstring); *conn* a psycopg connection."""
    return conn.execute(_count(POSSIBLE), _params()).fetchone()[0]


def reclassify(conn: Any, *, size: int = BATCH_SIZE, include_possible: bool = False) -> int:
    """Make each suspect origin ``written`` (and each possible one, when *include_possible*), every other
    kept, committing each batch; the records changed. *conn* a psycopg connection in autocommit mode."""
    upto = conn.execute(_UPTO).fetchone()[0]
    if upto is None:
        return 0
    after, total, batch = -1, 0, _batch(include_possible)
    while True:
        last, seen, changed = conn.execute(batch, _params(after=after, upto=upto, size=size)).fetchone()
        if not seen:
            return total
        after, total = last, total + changed


_WHAT = ("record(s) hold a namespace-qualified written rule (agent/<namespace>:<name>/<rule>) with its stored "
         "sentence, or a rule OPA's cached decision stated written, recorded as an operator's: this database may "
         "hold written rules misclassified by the intermediate #433 builds e53f09a or 9f0950f "
         "(docs/policy-text-rules.md, \"Upgrading\")")

_WHAT_POSSIBLE = ("record(s) hold a rule recorded as an operator's that may be written: a namespace-qualified "
                  "written-format rule with no stored sentence, or a rule outside every written format with one: "
                  "possible, unconfirmed misclassified written rules. An operator's rule with such an id (and "
                  "sentence) looks the same: records written after the upgrade whose decision was not cached are "
                  "counted too, so on a clean installation this count may be only operator rules. Use "
                  "--include-possible only after checking that none is an operator's rule")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m data_governance.risk.origin_recovery", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["check", "reclassify"])
    parser.add_argument("--yes", action="store_true", help="reclassify: confirm, and change the records")
    parser.add_argument("--include-possible", action="store_true",
                        help="reclassify: also the possible, unconfirmed rules (no stored sentence)")
    args = parser.parse_args(argv)
    import psycopg

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        count, possible = count_suspects(conn), count_possible(conn)
        print(f"MISCLASSIFIED_WRITTEN_SUSPECTS={count}")
        print(f"MISCLASSIFIED_WRITTEN_POSSIBLE={possible}")
        if count:
            print(f"{count} {_WHAT}")
        if possible:
            print(f"{possible} {_WHAT_POSSIBLE}")
        if args.action == "check" or not (count or (args.include_possible and possible)):
            return 0
        if not args.yes:
            print("nothing changed: re-run with --yes to record each such rule as written", file=sys.stderr)
            return 2
        changed = reclassify(conn, include_possible=args.include_possible)
        print(f"reclassified: {changed} record(s) now record those rules as written")
        return 0


if __name__ == "__main__":
    sys.exit(main())
