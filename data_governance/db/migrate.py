"""Migration CLI for the data-governance schema.

Per PROJECT.md §3 "Schema evolution / Invocation" the project ships a single
migration CLI: ``python -m data_governance.db.migrate`` runs ``alembic upgrade
head`` against the configured Postgres and exits zero on success. This is
invoked in k8s as an init container before the OTLP-receiver container starts
and manually in non-k8s deployments (ADR-0002).

The migration tooling lives next to the schema it manages — the Alembic
migrations under ``data_governance/db/migrations/`` — rather than inside any
one consumer (the OTLP receiver, future processors). Every consumer of the
schema runs the same CLI.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config


def _alembic_config() -> Config:
    """Load alembic.ini from the repo root.

    The config file's location is computed relative to this package so the
    CLI works regardless of the caller's working directory (k8s init
    containers, local dev runs).
    """
    repo_root = Path(__file__).resolve().parents[2]
    cfg_path = repo_root / "alembic.ini"
    cfg = Config(str(cfg_path))
    # Ensure script_location resolves correctly even when alembic.ini's
    # relative path is interpreted from the wrong cwd.
    migrations_dir = Path(__file__).resolve().parent / "migrations"
    cfg.set_main_option("script_location", str(migrations_dir))
    return cfg


def _database_revisions() -> list[str]:
    """The revisions ``alembic_version`` holds at ``$DATABASE_URL`` (none for a new database, or
    with no URL: alembic reports that). A bounded connection: it never hangs a migrate job."""
    import psycopg

    url = os.environ.get("DATABASE_URL")
    if not url:
        return []
    url = url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(url, connect_timeout=10) as conn:
        if conn.execute("SELECT to_regclass('public.alembic_version')").fetchone()[0] is None:
            return []
        return [row[0] for row in conn.execute("SELECT version_num FROM alembic_version")]


def _upgrade(_args: argparse.Namespace) -> int:
    """Run ``alembic upgrade head`` and return 0 on success; 2, before any change, when the
    database is at a revision that is not on this build's chain (a PR build's, which is
    reinstalled: :func:`~data_governance.db.schema_version.off_chain_message`).

    Idempotent by virtue of Alembic's version table — running this twice in
    a row leaves the second invocation a no-op.
    """
    from data_governance.db.schema_version import compiled_head, known_revisions, off_chain_message

    known = known_revisions()
    for revision in _database_revisions():
        if revision not in known:
            print(off_chain_message(revision, compiled_head()), file=sys.stderr)
            return 2
    cfg = _alembic_config()
    command.upgrade(cfg, "head")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m data_governance.db.migrate",
        description="Run Alembic migrations to head against $DATABASE_URL.",
    )
    parser.set_defaults(func=_upgrade)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
