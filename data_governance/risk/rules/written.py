"""Rules written from a policy's text: dg's store, its OPA and its start-up publish.

The contract is docs/policy-text-rules.md. A write carries the rules of one policy
version for one scope, the organisation or one agent; it replaces that scope's rules,
all or none: it is checked, the whole policy composed with it and compiled, published
to OPA and stored, in one transaction; if compiling or publishing fails, nothing is
stored and OPA keeps what it had.

The pure half (checking, composing, compiling: :class:`Write`, :func:`check_write`,
:func:`compose`, :func:`compile_composed`) moved to :mod:`sentry.data_rules.written`
and storing-then-publishing to :mod:`sentry.store` (s-and-p-team/sentry#13). What stays
in dg:

- the store: sentry's :class:`~sentry.store.postgres.PostgresRuleStore` on dg's own
  pool and the ``written_rules`` table dg's migration 0034 made (sentry's schema v1 is
  the same table; dg's alembic keeps owning it), composed with dg's catalogue
  (``RISK_RULES_SOURCE``, :func:`catalog.rules_source`);
- dg's OPA settings (``RISK_OPA_BASE_URL``, ``RISK_OPA_POLICY_ID``,
  ``RISK_OPA_TIMEOUT_SECONDS``), read at each call;
- :func:`sentences` for the verdict service, which runs in another process than the
  API that writes, so it reads what is stored rather than holding a policy;
- :func:`publish_stored_in_background`: at start, the stored rules are published again,
  under the writers' lock, so OPA serves them after a restart of the API. OPA keeps a
  policy pushed through its REST API in memory only: after a restart of OPA alone, the
  next write or the API's next start publishes again, and until then the risk engine's
  decisions are deferred (an error, never an allow).
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from collections.abc import Iterator
from typing import Any

import httpx

from sentry.data_rules import opa as _opa
from sentry.data_rules.catalog import CatalogUnavailable
from sentry.data_rules import written as _written
from sentry.data_rules.written import (  # noqa: F401
    AGENT,
    DEST_FIELDS,
    ENFORCEMENT_TYPES,
    ITEM_FIELDS,
    ORGANISATION,
    RULE_FIELDS,
    ComposedPolicy,
    Write,
    WriteRefused,
    check_write,
    compile_composed,
)
from sentry.store import PublishFailed, write_and_publish
from sentry.store import publish_stored as _publish_stored
from sentry.store.postgres import PostgresRuleStore

from data_governance import db
from data_governance.risk import config
from data_governance.risk.rules import catalog

__all__ = [
    "ORGANISATION",
    "AGENT",
    "ENFORCEMENT_TYPES",
    "Write",
    "WriteRefused",
    "PublishFailed",
    "check_write",
    "compose",
    "compile_composed",
    "store",
    "write",
    "stored",
    "sentences",
    "is_written",
    "publish_stored",
    "publish_stored_in_background",
]

log = logging.getLogger(__name__)

# sentry's store serialises writers on LOCK_KEY, dg's key (written._LOCK_KEY, 394_0001,
# before the move), so a dg process and any other writer of this table serialise.


def compose(org: Write | None, agents: list[Write]) -> dict[str, Any]:
    """The whole policy dg enforces, from dg's catalogue (:func:`catalog.rules_source`)."""
    return _written.compose(org, agents, source=catalog.rules_source())


def store() -> PostgresRuleStore:
    """The written rules on dg's pool, composed with dg's catalogue."""
    return PostgresRuleStore(db.SharedPool(), rules_source=catalog.rules_source())  # type: ignore[arg-type]


@contextlib.contextmanager
def _opa_client(base_url: str | None) -> Iterator[_opa.OpaClient]:
    """A client for publishing, on dg's settings: no retry (the start-up publish
    retries itself)."""
    with httpx.Client(base_url=base_url or config.OPA_BASE_URL, timeout=config.OPA_TIMEOUT_SECONDS) as http:
        yield _opa.OpaClient(http_client=http, decision_path=config.OPA_DECISION_PATH, max_retries=0)


def write(body: Any, *, scope_kind: str, agent_name: str = "", base_url: str | None = None) -> Write:
    """Check, compose, compile, publish and store one write (module docstring).
    Raises :class:`WriteRefused` or :class:`PublishFailed`, and then nothing has
    changed."""
    with _opa_client(base_url) as opa:
        composed = write_and_publish(
            store(), body, scope_kind=scope_kind, agent_name=agent_name, opa=opa, policy_id=config.OPA_POLICY_ID
        )
    new = composed.stored(scope_kind, agent_name)
    assert new is not None
    return new


def stored(scope_kind: str, agent_name: str = "") -> Write | None:
    return store().stored(scope_kind, agent_name)


def is_written(rule_key: str) -> bool:
    """Whether a triggered rule id names a rule written from a policy's text: the
    composed policy keys each one by its scope, ``org/<id>`` or ``agent/<agent>/<id>``
    (sentry's ``compose``); a shipped catalogue rule keeps its own id (``DG-001``, the
    fallback ``0000``)."""
    return _scope_of(rule_key) is not None


def _scope_of(rule_key: str) -> tuple[str, str] | None:
    """The scope a composed rule's key names: ``org/<id>`` or ``agent/<agent>/<id>``."""
    if rule_key.startswith("org/"):
        return ORGANISATION, ""
    if rule_key.startswith("agent/"):
        parts = rule_key.split("/", 2)
        if len(parts) == 3:
            return AGENT, parts[1]
    return None


def sentences(rule_keys: list[str]) -> list[str]:
    """The sentences of the written rules among *rule_keys*, in their order, each
    once; shipped rules have none. Reads only the scopes the keys name, and compiles
    nothing.

    sentry's store raises when it cannot read the rules_source's catalogue (it never takes
    that for a row's refusal). The sentences only name the rules: the verdict they go with
    is the record's, so such a read gives no sentences, logged, and the verdict is still
    answered, as when a row could not be read before."""
    scopes = list(dict.fromkeys(s for s in map(_scope_of, rule_keys) if s is not None))
    if not scopes:
        return []
    rules_store = store()
    try:
        writes = [w for w in (rules_store.stored(kind, agent) for kind, agent in scopes) if w is not None]
    except (CatalogUnavailable, OSError, ValueError, WriteRefused) as exc:
        # An unreadable catalogue (missing, or not JSON: a ValueError), or a key naming
        # a scope the store refuses: the verdict is answered without sentences.
        log.warning("written rules: no sentences, the catalogue could not be read (%s)", type(exc).__name__)
        return []
    text = {r["rule_id"]: r["source_text"] for w in writes for r in w.keyed_rules()}
    return list(dict.fromkeys(text[k] for k in rule_keys if k in text))


def publish_stored(*, base_url: str | None = None) -> str:
    """Compose, compile and publish what is stored; the compiled Rego.

    sentry's ``publish_stored`` does this under the writers' advisory lock (the store's
    ``publish_composed``, sentry's ``LOCK_KEY``), so a write that commits meanwhile is never
    overwritten in OPA by the older policy (the start-up publish retries for up to a minute,
    and two API replicas start together). dg must not hold that lock itself around the call:
    the store takes it on a connection of its own and would wait on dg's forever."""
    with _opa_client(base_url) as opa:
        return _publish_stored(store(), opa, policy_id=config.OPA_POLICY_ID).rego


def publish_stored_in_background(*, attempts: int = 30, delay: float = 2.0) -> threading.Thread:
    """:func:`publish_stored` until it succeeds or *attempts* run out: OPA or
    Postgres may come up after this process."""

    def run() -> None:
        for n in range(attempts):
            try:
                publish_stored()
                log.info("written rules: published the stored policy to OPA")
                return
            except Exception as exc:  # noqa: BLE001 — retried, then logged
                log.warning("written rules: publish at start failed (%d/%d): %s", n + 1, attempts, exc)
                time.sleep(delay)
        log.error("written rules: the stored policy was not published; OPA serves what it had")

    thread = threading.Thread(target=run, name="written-rules-publish", daemon=True)
    thread.start()
    return thread
