"""Correct the records #420's migration 0037 filled by their keys' prefix (#433 review, 2).

The first version of 0037 (on #420's branch) read every rule whose id begins ``org/`` or
``agent/`` as ``written``. An operator's ``org/platform/retention`` is one no written rule could
have had, so such a record gates the operator's outcome as a written block. 0037 now reads the
complete format of a written rule's id, but alembic does not run a stamped revision again: an
installation that ran #420's 0037 keeps what it filled. This revision corrects it: in each record,
a rule whose origin is ``written``, which #420's 0037 could have labelled (one of the record's fired
rules, its id beginning ``org/`` or ``agent/``: :data:`_CANDIDATE`; #433 review 2, 2), and whose id
has no format a written rule's id ever had (:data:`_WRITTEN_ID`, a copy of
``data_governance.risk.refusal.LEGACY_WRITTEN_ID_PATTERN``; a test keeps them equal) becomes
``operator``. A written origin outside that candidate set (``X1``, stated by OPA) is kept. Every id a written rule's could be keeps ``written`` (an
operator's ``org/legacy`` included: that fails closed, as 0037 does), and every ``operator``
origin is left as it is.

A database that ran the intermediate #433 build ``e53f09a`` is outside the supported upgrade set
(#433 review 2, 1): that build's 0037 read namespace-qualified ``agent/<ns>:<name>/<rule>`` ids as
``operator``, and this revision changes no ``operator`` origin. ``component status`` identifies such a
database, and ``python -m data_governance.risk.origin_recovery`` recovers it on the operator's word
(docs/policy-text-rules.md, "A database that ran #433's build e53f09a").

The correction keeps every origin OPA stated that the decision cache still shows: a written origin that the
interaction's latest cached decision (``interaction_policy_decisions``) at or before the record states ``written``
for that rule is OPA's, not #420's misreading, and is never selected (:data:`_STATED`, a frozen copy of
``data_governance.risk.origin_recovery._STATED``; a test keeps them equal; overnight r2, 1). sentry keys every
written rule ``org/<rule>`` or ``agent/<agent>/<rule>`` (``Write.keyed_rules``), within that format, and the sentry
dg pins from overnight r1 on refuses an operator's catalogue that states a rule's origin (overnight r1, 1), so OPA
never states ``written`` for an id outside it from then on. #420's builds, and every build before that one,
compiled such a catalogue's ``rule_origin: "written"``: a record OPA stated ``written`` for such a rule on one of
them, with no cached decision stating it (an uncacheable answer), holds the same ``written`` #420's 0037 set by
prefix and is made ``operator`` here, a residual on the #420 route as on 9f0950f's (docs/policy-text-rules.md,
"On the #420 route" and "A database that ran #433's build 9f0950f"; ``origin_recovery`` counts it possible when a
sentence is stored for the rule). On an installation upgraded from 0035 or earlier with today's 0037, it finds
nothing to correct.

As 0037 does (#420 review 5, 2; #433 review, 3), it runs in an autocommit block, one batch of
:data:`BATCH_SIZE` records (in ``seq`` order) per statement, up to the highest ``seq`` there when
it starts, so neither a long lock nor sustained ingestion holds it; ``alembic upgrade --sql``
emits a DO block that commits after each batch. A correction cut short is safe to run again.

The decision cache (``interaction_policy_decisions``) was never filled by 0037 and is not
touched. Downgrade leaves the corrected origins.

Revision ID: 0038_correct_rule_origins
Revises: 0037_backfill_rule_origins
Create Date: 2026-12-16
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0038_correct_rule_origins"
down_revision: Union[str, Sequence[str], None] = "0037_backfill_rule_origins"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


#: A copy of ``data_governance.risk.refusal.LEGACY_WRITTEN_ID_PATTERN`` (module docstring).
_WRITTEN_ID = (
    r"^(org/[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
    r"|agent/([A-Za-z0-9][A-Za-z0-9._-]{0,252}"
    r"|(?=[^/]{1,185}/)[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?:[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"/[A-Za-z0-9][A-Za-z0-9._-]{0,63})$"
)

#: Records checked per statement (per transaction). The alembic config's
#: ``attributes["rule_origins_batch_size"]`` overrides it (a test's).
BATCH_SIZE = 1000

#: A frozen copy of ``data_governance.risk.origin_recovery._STATED`` (a test keeps them equal; overnight r2, 1): the
#: origin OPA stated for the rule ``o.rule`` in the interaction's latest cached decision (interaction_policy_decisions)
#: made at or before record ``r``, one stating origins; NULL when there is none, or it states nothing for the rule.
_STATED = (
    "(SELECT d.rule_origins ->> o.rule FROM interaction_policy_decisions d WHERE d.interaction_id = r.interaction_id "
    "AND d.rule_origins IS NOT NULL AND d.evaluated_at <= r.computed_at ORDER BY d.evaluated_at DESC, d.version DESC "
    "LIMIT 1)"
)

# An origin the cached decision states written is OPA's, never a misreading (overnight r2, 1).
_NOT_STATED_WRITTEN = "coalesce(" + _STATED + ", '') <> 'written'"

# An origin #420's 0037 could have set to written by its prefix alone (#433 review 2, 2): a fired rule's (it
# filled one origin for each of the record's triggered_rule_ids) whose id begins org/ or agent/ (its LIKE
# 'org/%' OR LIKE 'agent/%', spelled without '%' so the generated SQL needs no escaping) and has no format a
# written rule's id ever had, and that the record's cached decision does not state written (overnight r2, 1). Any
# other written origin (X1, one OPA stated after 0036: sentry's compiler states origins independently of the id) is
# never selected nor changed.
_CANDIDATE = (
    "o.rule = ANY(r.triggered_rule_ids) AND (left(o.rule, 4) = 'org/' OR left(o.rule, 6) = 'agent/') "
    "AND o.rule !~ '" + _WRITTEN_ID + "' AND " + _NOT_STATED_WRITTEN
)

# A record holding such a written origin.
_MISREAD = (
    "EXISTS (SELECT 1 FROM jsonb_each_text(r.rule_origins) AS o(rule, origin) "
    "WHERE o.origin = 'written' AND " + _CANDIDATE + ")"
)

# Its origins, each such rule's made the operator's, every other kept.
_CORRECTED = (
    "(SELECT jsonb_object_agg(o.rule, CASE WHEN o.origin = '\"written\"'::jsonb AND " + _CANDIDATE + " "
    "THEN '\"operator\"'::jsonb ELSE o.origin END) FROM jsonb_each(r.rule_origins) AS o(rule, origin))"
)

_UPTO = "SELECT max(seq) FROM interaction_risk_records"

# One batch: the next records by seq after the last one seen and up to the bound, those misread
# corrected. Answers the batch's last seq and its size (rows seen, corrected or not).
_BATCH = (
    "WITH batch AS ("
    "  SELECT seq FROM interaction_risk_records WHERE seq > :after AND seq <= :upto ORDER BY seq LIMIT :size"
    "), corrected AS ("
    "  UPDATE interaction_risk_records r SET rule_origins = " + _CORRECTED + " "
    "  FROM batch WHERE r.seq = batch.seq AND r.rule_origins IS NOT NULL AND " + _MISREAD + ""
    ") SELECT max(seq), count(*) FROM batch"
)

# The same loop for ``alembic upgrade --sql`` (0037's _OFFLINE).
_OFFLINE = """DO $$
DECLARE
    after bigint := -1;
    upto bigint;
    last bigint;
    seen integer;
BEGIN
    SELECT max(seq) INTO upto FROM interaction_risk_records;
    LOOP
        WITH batch AS (
            SELECT seq FROM interaction_risk_records WHERE seq > after AND seq <= upto ORDER BY seq LIMIT {size}
        ), corrected AS (
            UPDATE interaction_risk_records r SET rule_origins = {corrected}
            FROM batch WHERE r.seq = batch.seq AND r.rule_origins IS NOT NULL AND {misread}
        ) SELECT max(seq), count(*) INTO last, seen FROM batch;
        EXIT WHEN seen = 0;
        after := last;
        COMMIT;
    END LOOP;
END $$"""


def upgrade() -> None:
    import sqlalchemy as sa
    from alembic import context

    attributes = context.config.attributes
    size = int(attributes.get("rule_origins_batch_size", BATCH_SIZE))
    on_batch = attributes.get("rule_origins_correct_on_batch")  # a test's: called after each batch commits
    with op.get_context().autocommit_block():
        if context.is_offline_mode():
            op.execute(_OFFLINE.format(size=size, corrected=_CORRECTED, misread=_MISREAD))
            return
        bind = op.get_bind()
        upto = bind.execute(sa.text(_UPTO)).scalar()
        if upto is None:  # no records
            return
        after = -1
        while True:
            last, seen = bind.execute(sa.text(_BATCH), {"after": after, "upto": upto, "size": size}).one()
            if not seen:
                break
            after = last
            if on_batch is not None:
                on_batch(after)


def downgrade() -> None:
    pass
