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
- :func:`quoted` for the verdict service: the sentences stored with the decision
  (migration 0035), never the policy stored now;
- :func:`publish_stored_in_background`: at start, the stored rules are published again,
  under the writers' lock, so OPA serves them after a restart of the API;
- :func:`watch_published_policy`: OPA keeps a policy pushed through its REST API in
  memory only, so the API checks every ``RISK_WRITTEN_POLICY_CHECK_SECONDS`` (30) that
  OPA still serves exactly the stored policy, and publishes the stored rules again when
  OPA answers 404 (a restart of OPA alone, issue #421) or serves another policy (a write
  reported as failed whose put back failed too, #419's re-review). Until then the risk engine's decisions are deferred
  (an error, never an allow).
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
from sentry.data_rules import written as _written
from sentry.data_rules.rego import ORIGIN_WRITTEN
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
from sentry.store import republish_if_stale as _republish_if_stale
from sentry.store.postgres import PostgresRuleStore

from data_governance import db
from data_governance.risk import config
from data_governance.risk.rules import agents, catalog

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
    "refusals",
    "stored",
    "effective_policy",
    "quoted",
    "is_written",
    "publish_stored",
    "publish_stored_in_background",
    "republish_if_missing",
    "republish_if_stale",
    "watch_published_policy",
    "verify_published",
]

log = logging.getLogger(__name__)

# sentry's store serialises writers on LOCK_KEY, dg's key (written._LOCK_KEY, 394_0001,
# before the move), so a dg process and any other writer of this table serialise.


def compose(org: Write | None, agents: list[Write]) -> dict[str, Any]:
    """The whole policy dg enforces, from dg's catalogue (:func:`catalog.rules_source`)."""
    return _written.compose(org, agents, source=catalog.rules_source())


_STORES: dict[Any, PostgresRuleStore] = {}
_STORES_LOCK = threading.Lock()


def store() -> PostgresRuleStore:
    """The written rules on dg's pool, composed with dg's catalogue: one store per
    catalogue (``RISK_RULES_SOURCE`` is read at each call, so a changed setting gets its
    own), not a new one on every call."""
    source = catalog.rules_source()
    key = str(source) if source is not None else None
    with _STORES_LOCK:
        found = _STORES.get(key)
        if found is None:
            found = _STORES[key] = PostgresRuleStore(db.SharedPool(), rules_source=source)  # type: ignore[arg-type]
        return found


@contextlib.contextmanager
def _opa_client(base_url: str | None) -> Iterator[_opa.OpaClient]:
    """A client for publishing, on dg's settings: no retry (the start-up publish
    retries itself)."""
    with httpx.Client(base_url=base_url or config.OPA_BASE_URL, timeout=config.OPA_TIMEOUT_SECONDS) as http:
        yield _opa.OpaClient(http_client=http, decision_path=config.OPA_DECISION_PATH, max_retries=0)


def write(body: Any, *, scope_kind: str, agent_name: str = "", base_url: str | None = None,
          may_replace: Any = None) -> Write:
    """Check, compose, compile, publish and store one write (module docstring).
    Raises :class:`WriteRefused` or :class:`PublishFailed` (or what *may_replace* raised:
    sentry's ``RuleStore.replace`` calls it with the scope's stored writer, under its write
    lock, on its own connection), and then nothing has changed."""
    with _opa_client(base_url) as opa:
        composed = write_and_publish(
            store(), body, scope_kind=scope_kind, agent_name=agent_name, opa=opa, policy_id=config.OPA_POLICY_ID,
            may_replace=may_replace,
        )
    new = composed.stored(scope_kind, agent_name)
    assert new is not None
    return new


def refusals(body: Any, *, scope_kind: str, agent_name: str = "", scope_known: bool = True) -> list[str]:
    """Every reason :func:`write` refuses *body*, nothing composed into what is stored, published or
    kept (sentry's ``refusals``): the write check's, and the compile stage's (a rule id that names
    a written rule and an operator's catalogue rule, say) for the rules that pass it, composed
    with what is stored (overnight r3, 2). :func:`write` refuses with the same reasons.

    *scope_known* false: *agent_name* is a stand-in for an agent the request does not name, so only
    the compile checks that do not depend on the scope run (sentry's ``scope_known``; #433 review 3)."""
    extra = {} if scope_known else {"scope_known": False}  # passed only when not sentry's default
    return store().refusals(body, scope_kind=scope_kind, agent_name=agent_name, **extra)


# What every stored row is, in one digest: any write (sentry's upsert sets written_at, and
# the rows' content is hashed too) changes it.
_STORE_VERSION_SQL = (
    "SELECT count(*), coalesce(md5(string_agg(md5(w::text), ',' ORDER BY w.scope_kind, w.agent_name)), '') "
    "FROM written_rules w"
)
_COMPOSED_LOCK = threading.Lock()
_COMPOSED: tuple[tuple[Any, ...], dict[str, Any]] | None = None


def effective_policy(tx: db.Transaction | None = None) -> dict[str, Any]:
    """The policy OPA decides with, composed from what is stored (sentry's ``composed()``):
    the organisation's rules (the catalogue's until one is written) and every agent's, each
    keyed by its scope. Composed (and compiled) only when the store or the catalogue changed
    since the last call: the key is the stored rows' digest and the catalogue envelope sentry
    holds (the same object while its file is unchanged). Read it, never change it. Raises
    what reading the store raises.

    *tx*, when given, is the caller's open transaction: the store is read on its connection,
    so a caller inside a transaction (the alerts) never takes a second connection from the
    pool (#419's re-review)."""
    global _COMPOSED
    source = catalog.rules_source()
    envelope = catalog.load_rules_source()
    if tx is None:
        with db.transaction() as own:
            version = tuple(own.fetch_one(_STORE_VERSION_SQL))
    else:
        version = tuple(tx.fetch_one(_STORE_VERSION_SQL))
    key = (str(source), version)
    with _COMPOSED_LOCK:
        held = _COMPOSED
    if held is not None and held[0] == key and held[1]["_envelope"] is envelope:
        return held[1]["policy"]
    policy = (store().composed() if tx is None else store().composed(tx.connection)).policy
    with _COMPOSED_LOCK:
        _COMPOSED = (key, {"_envelope": envelope, "policy": policy})
    return policy


def stored(scope_kind: str, agent_name: str = "") -> Write | None:
    return store().stored(scope_kind, agent_name)


def is_written(rule_key: str) -> bool:
    """Whether a triggered rule id is keyed as the composed policy keys a written rule,
    ``org/<id>`` or ``agent/<agent>/<id>`` (sentry's ``compose``). Its key only: an operator's
    catalogue may name a rule so too, so no decision is made by it; whether a fired rule is
    written is its origin, which OPA states (:mod:`data_governance.risk.refusal`, #420 review
    3, 12)."""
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


def quoted(rule_keys: list[str], said: dict[str, str], origins: dict[str, str] | None = None) -> list[str]:
    """The sentences of the written rules among *rule_keys*, in their order, each once,
    from *said*: the sentences stored with the decision (OPA's ``rule_explanations`` when
    it decided, migration 0035), never the policy stored now, so a later version that
    reuses or removes a rule id leaves an earlier refusal's quotation as it was. A rule is
    written by *origins* (OPA's ``rule_origins``, migration 0036), never by its id; with no
    origins recorded (``None``: a decision from before 0036, dg main's, which has no written
    rules) every rule is an operator's, and operator rules quote nothing."""
    origins = origins or {}
    return list(dict.fromkeys(
        said[k] for k in rule_keys if isinstance(said.get(k), str) and origins.get(k) == ORIGIN_WRITTEN))


def publish_stored(*, base_url: str | None = None) -> str:
    """Compose, compile and publish what is stored; the compiled Rego.

    sentry's ``publish_stored`` does this under the writers' advisory lock (the store's
    ``publish_composed``, sentry's ``LOCK_KEY``), so a write that commits meanwhile is never
    overwritten in OPA by the older policy (the start-up publish retries for up to a minute,
    and two API replicas start together). dg must not hold that lock itself around the call:
    the store takes it on a connection of its own and would wait on dg's forever."""
    with _opa_client(base_url) as opa:
        return _publish_stored(store(), opa, policy_id=config.OPA_POLICY_ID).rego


_BARE_SQL = "SELECT scope_kind, agent_name, rules FROM written_rules"


def log_bare_agent_policies() -> list[str]:
    """Log, once, the agent names stored before #419 under a bare name rather than a workload
    identity (:mod:`.agents`): an agent's scope, or a rule's ``unless.processing_agents``. They
    match no agent (fail closed) until written again as ``namespace/name``. The names found."""
    with db.transaction() as tx:
        rows = tx.fetch_all(_BARE_SQL)
    names = agents.bare_names(rows)
    if names:
        log.warning("written rules: %d agent name(s) are stored without a namespace (%s) and match no agent "
                    "until written again as namespace/name", len(names), ", ".join(n[:64] for n in names[:20]))
    return names


def publish_stored_in_background(*, attempts: int = 30, delay: float = 2.0) -> threading.Thread:
    """:func:`publish_stored` until it succeeds or *attempts* run out: OPA or
    Postgres may come up after this process."""

    def run() -> None:
        for n in range(attempts):
            try:
                publish_stored()
                log.info("written rules: published the stored policy to OPA")
                try:
                    log_bare_agent_policies()
                except Exception as exc:  # noqa: BLE001 — a log line only
                    log.warning("written rules: could not look for bare agent names (%s)", type(exc).__name__)
                return
            except Exception as exc:  # noqa: BLE001 — retried, then logged
                log.warning("written rules: publish at start failed (%d/%d): %s", n + 1, attempts, exc)
                time.sleep(delay)
        log.error("written rules: the stored policy was not published; OPA serves what it had")

    thread = threading.Thread(target=run, name="written-rules-publish", daemon=True)
    thread.start()
    return thread


def republish_if_stale(*, base_url: str | None = None) -> bool:
    """Ask OPA for the policy it serves (``GET /v1/policies/<RISK_OPA_POLICY_ID>``) and publish
    the stored rules again unless it is exactly the policy composed from the store (sentry's
    ``republish_if_stale``: a 404 after OPA restarted, and any other policy, such as a write the
    API reported as failed whose put back failed too, #419's re-review). The publish is
    :func:`publish_stored`'s, recomposed under sentry's writers' lock; never a cached copy, and
    never this module's own lock, which sentry's would wait on. Whether it published. Raises
    what the check or the publish raised: the caller logs it and asks again."""
    with _opa_client(base_url) as opa:
        return _republish_if_stale(store(), opa, policy_id=config.OPA_POLICY_ID)


#: The name it had, when only a missing policy was published again.
republish_if_missing = republish_if_stale


def watch_published_policy(
    stop: threading.Event, *, period: float | None = None, base_url: str | None = None
) -> threading.Thread | None:
    """Check every *period* seconds (``RISK_WRITTEN_POLICY_CHECK_SECONDS``) that OPA serves the
    stored policy, and publish the stored rules again when it has none or another one
    (:func:`republish_if_stale`), until *stop* is set. A failed check or publish (OPA or
    Postgres unreachable) is logged and tried again at the next period; it never ends the
    loop. ``None`` (no thread) when the period is 0 or less."""
    period = config.WRITTEN_POLICY_CHECK_SECONDS if period is None else period
    if period <= 0:
        return None

    def run() -> None:
        while not stop.wait(period):
            try:
                if republish_if_stale(base_url=base_url):
                    log.warning("written rules: OPA did not serve the stored policy %s; published the stored "
                                "rules again", config.OPA_POLICY_ID)
            except Exception as exc:  # noqa: BLE001 — logged, checked again next period
                # sentry's and dg's messages name a status or an error type, never an answer's body.
                log.warning("written rules: checking OPA's policy failed (%s: %s); checking again in %gs",
                            type(exc).__name__, exc, period)

    thread = threading.Thread(target=run, name="written-rules-watch", daemon=True)
    thread.start()
    return thread


def _sha256(text: str) -> str:
    import hashlib  # noqa: PLC0415

    return hashlib.sha256(text.strip().encode()).hexdigest()


def verify_published(*, wait_seconds: float = 90.0, interval: float = 3.0, base_url: str | None = None) -> str:
    """Whether OPA serves the policy the API stores, for the installer's check with written
    policies on (deploy/component.py ``check_policy``): the SHA-256 of the policy composed from
    the store now (its text, stripped), once OPA's policy ``RISK_OPA_POLICY_ID`` has that text,
    OPA loads no other module of dg's package (a policy from disk beside the API's would
    conflict), and the decision endpoint answers a decision. Asked again every *interval*
    seconds for up to *wait_seconds* (the API publishes at start in the background); then
    :class:`PublishFailed` saying what differs. Never quotes the policy's text."""
    base = (base_url or config.OPA_BASE_URL).rstrip("/")
    deadline = time.monotonic() + wait_seconds
    while True:
        problem = None
        try:
            expected = _sha256(store().composed().rego)
            modules = httpx.get(f"{base}/v1/policies", timeout=config.OPA_TIMEOUT_SECONDS).json().get("result") or []
            served = {m.get("id"): _sha256(m.get("raw") or "") for m in modules if isinstance(m, dict)}
            others = sorted(str(i) for i in served if i != config.OPA_POLICY_ID)
            if served.get(config.OPA_POLICY_ID) != expected:
                problem = "OPA's policy differs from the API's stored policy"
            elif others:
                problem = f"OPA also loads module(s) {', '.join(o[:80] for o in others[:5])} beside the API's policy"
            else:
                decision = httpx.post(f"{base}{config.OPA_DECISION_PATH}", json={"input": {}},
                                      timeout=config.OPA_TIMEOUT_SECONDS).json().get("result")
                if not (isinstance(decision, dict) and decision.get("risk_level")
                        and isinstance(decision.get("triggered_rules"), list)):
                    problem = "OPA's decision endpoint has no valid policy result"
                else:
                    return expected
        except Exception as exc:  # noqa: BLE001 — asked again until the deadline
            problem = f"OPA or the store could not be read ({type(exc).__name__})"
        if time.monotonic() >= deadline:
            raise PublishFailed(problem)
        time.sleep(interval)
