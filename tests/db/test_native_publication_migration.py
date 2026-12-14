"""Upgrade an existing native stream without changing its stored cursor positions."""

import psycopg
from alembic import command

from data_governance.db.migrate import _alembic_config


def test_first_allocations_exceed_existing_rows_and_cursors(pg_dsn: str, monkeypatch) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    config = _alembic_config()
    command.upgrade(config, "0033_interaction_risk_tiers")

    with psycopg.connect(pg_dsn) as conn:
        conn.execute(
            "INSERT INTO entities (id, kind, natural_key, display_name, detected_from, seq, original_seq) "
            "VALUES ('old-entity', 'agent', 'agent:existing', 'Existing', 'test', 9001, 12)"
        )
        conn.execute(
            "INSERT INTO interaction_payloads (content_hash, content, byte_size, seq) "
            "VALUES ('old-hash', 'null', 4, 23001)"
        )
        conn.execute(
            "INSERT INTO interaction_legs (interaction_id, leg_type, payload_hash, seq) "
            "VALUES ('old-interaction', 'request', 'old-hash', 35001)"
        )
        conn.execute(
            "INSERT INTO processor_state (processor_name, last_processed_seq) VALUES "
            "('entity_ready', 10000), ('classification', 22000), ('leg_ready', 34000), "
            "('data_lineage', 36000), ('label_lineage', 37000), ('interactions', 100000)"
        )

    command.upgrade(config, "0034_native_publication")

    with psycopg.connect(pg_dsn) as conn:
        conn.execute(
            "INSERT INTO entities (id, kind, natural_key, display_name, detected_from, original_seq) "
            "VALUES ('new-entity', 'agent', 'agent:new', 'New', 'test', 13)"
        )
        conn.execute(
            "INSERT INTO interaction_payloads (content_hash, content, byte_size) "
            "VALUES ('new-hash', 'null', 4)"
        )
        conn.execute(
            "INSERT INTO interaction_legs (interaction_id, leg_type, payload_hash) "
            "VALUES ('new-interaction', 'request', 'new-hash')"
        )

        assert conn.execute("SELECT id, seq, original_seq FROM entities ORDER BY seq").fetchall() == [
            ('old-entity', 9001, 12), ('new-entity', 10001, 13),
        ]
        assert conn.execute("SELECT content_hash, seq FROM interaction_payloads ORDER BY seq").fetchall() == [
            ('old-hash', 23001), ('new-hash', 23002),
        ]
        assert conn.execute(
            "SELECT interaction_id, payload_hash, seq FROM interaction_legs ORDER BY seq"
        ).fetchall() == [
            ('old-interaction', 'old-hash', 35001), ('new-interaction', 'new-hash', 37001),
        ]
        assert dict(conn.execute(
            "SELECT processor_name, last_processed_seq FROM processor_state"
        ).fetchall()) == {
            'entity_ready': 10000, 'classification': 22000, 'leg_ready': 34000,
            'data_lineage': 36000, 'label_lineage': 37000, 'interactions': 100000,
        }
