"""Find, and on the operator's word reclassify, the written rules the intermediate #433 build
``e53f09a`` may have recorded as an operator's (#433 review 2, 1).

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

Run in dg's API pod (it holds ``DATABASE_URL``)::

    python -m data_governance.risk.origin_recovery check
    python -m data_governance.risk.origin_recovery reclassify --yes

``check`` prints ``MISCLASSIFIED_WRITTEN_SUSPECTS=<count>`` (records) and changes nothing.
``reclassify`` without ``--yes`` prints the count and changes nothing (exit 2); with ``--yes`` it
makes each suspect origin ``written``, every other origin kept, in batches by ``seq`` (each its own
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

__all__ = ["BATCH_SIZE", "SUSPECT", "count_suspects", "main", "reclassify"]

#: Records changed per statement (per transaction) by :func:`reclassify`.
BATCH_SIZE = 1000


def _suspect(origin: str) -> str:
    """The test of one origin ``o.rule``/*origin* (its text) of record ``r`` (module docstring)."""
    return (
        f"{origin} = 'operator' AND o.rule = ANY(r.triggered_rule_ids) AND strpos(o.rule, ':') > 0 "
        "AND o.rule ~ %(pattern)s AND coalesce(r.rule_sentences ->> o.rule, '') <> ''"
    )


#: A suspect origin of record ``r`` (module docstring), ``o`` one of ``jsonb_each_text(r.rule_origins)``.
SUSPECT = _suspect("o.origin")

_HOLDS_SUSPECT = (
    "r.rule_origins IS NOT NULL AND EXISTS (SELECT 1 FROM jsonb_each_text(r.rule_origins) AS o(rule, origin) "
    "WHERE " + SUSPECT + ")"
)

_COUNT = "SELECT count(*) FROM interaction_risk_records r WHERE " + _HOLDS_SUSPECT

_UPTO = "SELECT max(seq) FROM interaction_risk_records"

_BATCH = (
    "WITH batch AS ("
    "  SELECT seq FROM interaction_risk_records WHERE seq > %(after)s AND seq <= %(upto)s ORDER BY seq "
    "  LIMIT %(size)s"
    "), changed AS ("
    "  UPDATE interaction_risk_records r SET rule_origins = (SELECT jsonb_object_agg(o.rule, CASE WHEN "
    + _suspect("o.origin #>> '{}'") + " THEN '\"written\"'::jsonb ELSE o.origin END) "
    "  FROM jsonb_each(r.rule_origins) AS o(rule, origin)) "
    "  FROM batch WHERE r.seq = batch.seq AND " + _HOLDS_SUSPECT + " RETURNING 1"
    ") SELECT max(seq), count(*), (SELECT count(*) FROM changed) FROM batch"
)


def _params(**extra: Any) -> dict[str, Any]:
    return {"pattern": LEGACY_WRITTEN_ID_PATTERN} | extra


def count_suspects(conn: Any) -> int:
    """The records holding a suspect origin (module docstring); *conn* a psycopg connection."""
    return conn.execute(_COUNT, _params()).fetchone()[0]


def reclassify(conn: Any, *, size: int = BATCH_SIZE) -> int:
    """Make each suspect origin ``written``, every other kept, committing each batch; the records
    changed. *conn* a psycopg connection in autocommit mode."""
    upto = conn.execute(_UPTO).fetchone()[0]
    if upto is None:
        return 0
    after, total = -1, 0
    while True:
        last, seen, changed = conn.execute(_BATCH, _params(after=after, upto=upto, size=size)).fetchone()
        if not seen:
            return total
        after, total = last, total + changed


_WHAT = ("record(s) hold a namespace-qualified written rule (agent/<namespace>:<name>/<rule>) with its stored "
         "sentence recorded as an operator's: this database may hold written rules misclassified by the "
         "intermediate #433 build e53f09a (docs/policy-text-rules.md, \"Upgrading\")")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m data_governance.risk.origin_recovery", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["check", "reclassify"])
    parser.add_argument("--yes", action="store_true", help="reclassify: confirm, and change the records")
    args = parser.parse_args(argv)
    import psycopg

    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        count = count_suspects(conn)
        print(f"MISCLASSIFIED_WRITTEN_SUSPECTS={count}")
        if count:
            print(f"{count} {_WHAT}")
        if args.action == "check" or not count:
            return 0
        if not args.yes:
            print("nothing changed: re-run with --yes to record each such rule as written", file=sys.stderr)
            return 2
        changed = reclassify(conn)
        print(f"reclassified: {changed} record(s) now record those rules as written")
        return 0


if __name__ == "__main__":
    sys.exit(main())
