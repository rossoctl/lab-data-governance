"""Correct the qualified ids #433's build 9f0950f labelled written beyond sentry's bound (#433 review 2, gap 3).

That build's 0037 and 0038 read a namespace-qualified written id, ``agent/<namespace>:<name>/<rule>``, with
up to 253 characters after the namespace (:data:`_9F0950F_WRITTEN_ID`, frozen as it ran). sentry's writer
never produced a qualified name ``<namespace>:<name>`` over 185 characters (b7fb6ab's ``MAX_AGENT_NAME``,
applied to the whole name; ``data_governance.risk.refusal.LEGACY_WRITTEN_ID_PATTERN``), so such a rule can't
be a genuine written rule: it is an operator's, gated as a written block. A database that ran that build is
stamped at 0038, and alembic does not run a stamped revision again, so today's 0038 (which would correct it)
never runs there. This revision does: in each record, an origin ``written`` for one of the record's fired
rules (``triggered_rule_ids``) whose id begins ``agent/``, has ``:`` in its agent part, has the qualified
shape 9f0950f read as written, whose ``<namespace>:<name>`` exceeds 185 characters, and that the interaction's
latest cached decision (``interaction_policy_decisions``) at or before the record does not state ``written`` for
that rule (:data:`_CANDIDATE`; :data:`_STATED`, a frozen copy of ``data_governance.risk.origin_recovery._STATED``,
a test keeps them equal; overnight r2, 1) becomes ``operator``. Every other origin is kept.

On every other route it finds nothing but what OPA stated: today's 0038 already made such an origin the
operator's (it matches no format a written rule's id ever had), and sentry keys a written rule within that format,
so OPA states ``written`` for such an id only for an operator's catalogue rule stating ``rule_origin: "written"``.
The sentry dg pins from overnight r1 on refuses such a catalogue (overnight r1, 1); #420's builds, and every build
before that one, compiled it. A record OPA stated ``written`` for such a rule on one of them is kept when its cached
decision states it; with none (an uncacheable answer) it holds the same ``written`` an earlier migration labelled
and is made ``operator`` here too, a residual on the #420 route as on 9f0950f's, counted possible by
``data_governance.risk.origin_recovery`` when a sentence is stored for the rule and recovered on the operator's
word (docs/policy-text-rules.md, "On the #420 route" and "A database that ran #433's build 9f0950f").

As 0037 and 0038 do, it runs in an autocommit block, one batch of :data:`BATCH_SIZE` records (in ``seq``
order) per statement, up to the highest ``seq`` there when it starts; ``alembic upgrade --sql`` emits a DO
block that commits after each batch. A correction cut short is safe to run again. Downgrade leaves the
corrected origins.

Revision ID: 0039_correct_qualified_origins
Revises: 0038_correct_rule_origins
Create Date: 2026-12-16
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0039_correct_qualified_origins"
down_revision: Union[str, Sequence[str], None] = "0038_correct_rule_origins"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


#: The format of a written id #433's build 9f0950f read (its 0037 and 0038), frozen as it ran; a test keeps
#: it equal to that build's.
_9F0950F_WRITTEN_ID = (
    r"^(org/[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
    r"|agent/([a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?:)?[A-Za-z0-9][A-Za-z0-9._-]{0,252}"
    r"/[A-Za-z0-9][A-Za-z0-9._-]{0,63})$"
)

#: The longest qualified ``<namespace>:<name>`` sentry's writer produced (b7fb6ab's ``MAX_AGENT_NAME``).
MAX_QUALIFIED_NAME = 185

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

# An origin 9f0950f could have labelled written beyond the bound (module docstring).
_CANDIDATE = (
    "o.rule = ANY(r.triggered_rule_ids) AND left(o.rule, 6) = 'agent/' "
    "AND strpos(split_part(o.rule, '/', 2), ':') > 0 AND o.rule ~ '" + _9F0950F_WRITTEN_ID + "' "
    "AND length(split_part(o.rule, '/', 2)) > " + str(MAX_QUALIFIED_NAME) + " AND " + _NOT_STATED_WRITTEN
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

# One batch, as 0038's: the next records by seq after the last one seen and up to the bound, those misread
# corrected. Answers the batch's last seq and its size (rows seen, corrected or not).
_BATCH = (
    "WITH batch AS ("
    "  SELECT seq FROM interaction_risk_records WHERE seq > :after AND seq <= :upto ORDER BY seq LIMIT :size"
    "), corrected AS ("
    "  UPDATE interaction_risk_records r SET rule_origins = " + _CORRECTED + " "
    "  FROM batch WHERE r.seq = batch.seq AND r.rule_origins IS NOT NULL AND " + _MISREAD + ""
    ") SELECT max(seq), count(*) FROM batch"
)

# The same loop for ``alembic upgrade --sql`` (0038's _OFFLINE).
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
    on_batch = attributes.get("rule_origins_correct_qualified_on_batch")  # a test's: called after each batch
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
