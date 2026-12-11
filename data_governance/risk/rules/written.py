"""Rules written from a policy's text: checked, stored, compiled, published (issue #394).

The contract is docs/policy-text-rules.md. A write carries the rules of one
policy version for one scope, the organisation or one agent; it replaces that
scope's rules, all or none:

1. every rule is checked against the subset of dg's rule format a rule from
   text may use, then the whole policy against ``policy.schema.json``;
2. the policy is composed: the organisation's rules (the shipped catalogue
   while none has been written) and every agent's, each keyed
   ``org/<rule_id>`` or ``agent/<agent>/<rule_id>``;
3. it is compiled with dg's own compiler, published to OPA, and stored, in
   one transaction: if compiling or publishing fails, nothing is stored and
   OPA keeps what it had.

At start the stored rules are composed, compiled and published again
(:func:`publish_stored`), under the writers' lock, so OPA serves them after a
restart of the API. OPA keeps a policy pushed through its REST API in memory
only: after a restart of OPA alone, the stored rules are published again by the
next write or the API's next start, and until then OPA has no written policy
and the risk engine's decisions are deferred (an error, never an allow).
"""

from __future__ import annotations

import copy
import dataclasses
import json
import logging
import re
import threading
import time
from typing import Any

import httpx
import jsonschema

from data_governance import db
from data_governance.risk import config
from data_governance.risk.rules import catalog
from data_governance.risk.rules.rego import compile_policy

__all__ = [
    "ORGANISATION",
    "AGENT",
    "ENFORCEMENT_TYPES",
    "Write",
    "WriteRefused",
    "PublishFailed",
    "check_write",
    "compose",
    "write",
    "stored",
    "sentences",
    "publish_stored",
]

log = logging.getLogger(__name__)

ORGANISATION = "organisation"
AGENT = "agent"

# What a rule from text may ask for; the four after block are refused by the
# caller in the first version, which names them (contract section 4).
ENFORCEMENT_TYPES = ("block", "mask", "redact", "require_approval", "escalate")

_RULE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_AGENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,252}")

# The subset of dg's rule format a rule written from text may use.
_RULE_FIELDS = {
    "rule_id", "rule_name", "rule_categories", "rule_sources", "source_text",
    "event_type", "data_items", "data_lineage", "data_destinations",
    "processing_agents", "unless", "rule_decision",
}
_ITEM_FIELDS = {"regulatory_tags", "list_of_entities", "entities", "classification_level"}
_DEST_FIELDS = {
    "data_destination_types", "data_destination_categories",
    "data_destination_trust_level", "data_destination_trust_level_category",
}
_LOCK_KEY = 394_0001


class WriteRefused(ValueError):
    """A write dg does not take, with every reason."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


class PublishFailed(RuntimeError):
    """OPA did not take the compiled policy."""


@dataclasses.dataclass(frozen=True)
class Write:
    scope_kind: str
    agent_name: str  # "" for the organisation
    policy: dict[str, str]
    writer: str
    rules: list[dict[str, Any]]  # as written
    unclear: list[dict[str, str]]

    @property
    def scope(self) -> dict[str, Any]:
        if self.scope_kind == ORGANISATION:
            return {"kind": ORGANISATION}
        return {"kind": AGENT, "processing_agents": [self.agent_name]}

    @property
    def prefix(self) -> str:
        return "org/" if self.scope_kind == ORGANISATION else f"agent/{self.agent_name}/"

    def keyed_rules(self) -> list[dict[str, Any]]:
        """The rules as dg compiles them: keyed by scope, the explanation the
        sentence, an agent's scope its ``processing_agents``."""
        out = []
        for rule in self.rules:
            keyed = copy.deepcopy(rule)
            keyed["rule_id"] = self.prefix + rule["rule_id"]
            keyed.setdefault("rule_name", keyed["rule_id"])
            keyed.setdefault("rule_categories", [])
            keyed.setdefault("rule_sources", [{"document_name": self.policy["name"],
                                               "version": self.policy["version"]}])
            keyed["rule_decision"]["explanation"] = rule["source_text"]
            keyed["rule_decision"].setdefault("confidence", 1.0)
            keyed["rule_decision"].setdefault(
                "risk_level", "high" if keyed["rule_decision"]["enforcement_type"] == "block" else "medium")
            keyed["rule_decision"].setdefault("allowed_actions", [])
            if self.scope_kind == AGENT:
                keyed["processing_agents"] = [{"agent_name": self.agent_name}]
            out.append(keyed)
        return out

    def answer(self) -> dict[str, Any]:
        return {"policy": self.policy, "scope": self.scope, "writer": self.writer,
                "rules": [self.prefix + r["rule_id"] for r in self.rules], "unclear": self.unclear}

    def stored_form(self) -> dict[str, Any]:
        return {**self.answer(), "rules": self.rules}


def _nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _check_rule(rule: Any, i: int, write_scope: tuple[str, str]) -> list[str]:
    where = f"rules[{i}]"
    if not isinstance(rule, dict):
        return [f"{where}: a rule is an object"]
    errors = []
    extra = set(rule) - _RULE_FIELDS
    if extra:
        errors.append(f"{where}: a rule written from text does not use {', '.join(sorted(extra))}")
    if not isinstance(rule.get("rule_id"), str) or not _RULE_ID.fullmatch(rule["rule_id"]):
        errors.append(f"{where}: rule_id is 1 to 64 letters, digits, '.', '_' or '-'")
    if not _nonempty_str(rule.get("source_text")):
        errors.append(f"{where}: source_text, the sentence verbatim, is required")
    items = rule.get("data_items", [])
    if not isinstance(items, list) or len(items) > 1:
        errors.append(f"{where}: data_items has at most one entry")
    else:
        for item in items:
            if not isinstance(item, dict):
                continue
            extra = set(item) - _ITEM_FIELDS
            if extra:
                errors.append(f"{where}.data_items[0]: does not use {', '.join(sorted(extra))}")
            entities = item.get("entities")
            if entities is not None and (
                not isinstance(entities, list) or len(entities) != 1
                or not isinstance(entities[0], dict) or set(entities[0]) != {"category"}
            ):
                errors.append(f"{where}.data_items[0].entities: one entry naming only a category")
    dests = rule.get("data_destinations", [])
    if not isinstance(dests, list) or len(dests) > 1:
        errors.append(f"{where}: data_destinations has at most one entry")
    else:
        for dest in dests:
            if isinstance(dest, dict) and set(dest) - _DEST_FIELDS:
                errors.append(f"{where}.data_destinations[0]: does not use "
                              f"{', '.join(sorted(set(dest) - _DEST_FIELDS))}")
    lineage = rule.get("data_lineage")
    if lineage is not None and (not isinstance(lineage, dict) or set(lineage) != {"transformations"}):
        errors.append(f"{where}.data_lineage: names transformations only")
    agents = rule.get("processing_agents")
    if agents is not None:
        kind, name = write_scope
        if kind != AGENT or agents != [{"agent_name": name}]:
            errors.append(f"{where}: processing_agents is set by an agent's scope, and names that agent only")
    decision = rule.get("rule_decision")
    if not isinstance(decision, dict) or decision.get("enforcement_type") not in ENFORCEMENT_TYPES:
        errors.append(f"{where}: rule_decision.enforcement_type is one of {', '.join(ENFORCEMENT_TYPES)}")
    return errors


def check_write(body: Any, *, scope_kind: str, agent_name: str = "") -> Write:
    """*body* as a :class:`Write` for the scope its path names, or
    :class:`WriteRefused` with every reason. Does not compile."""
    if scope_kind == AGENT and not _AGENT_NAME.fullmatch(agent_name or ""):
        raise WriteRefused([f"agent name {agent_name!r} is not a name"])
    if not isinstance(body, dict):
        raise WriteRefused(["a write is an object"])
    errors = []
    extra = set(body) - {"policy", "scope", "writer", "rules", "unclear"}
    if extra:
        errors.append(f"unknown field(s): {', '.join(sorted(extra))}")
    policy = body.get("policy")
    if not (isinstance(policy, dict) and set(policy) == {"name", "version"}
            and all(_nonempty_str(v) for v in policy.values())):
        errors.append("policy is {\"name\": …, \"version\": …}")
    expected = ({"kind": ORGANISATION} if scope_kind == ORGANISATION
                else {"kind": AGENT, "processing_agents": [agent_name]})
    if body.get("scope") != expected:
        errors.append(f"scope must be {json.dumps(expected)}, as the path says")
    if not _nonempty_str(body.get("writer")):
        errors.append("writer names the system that writes")
    rules = body.get("rules")
    if not isinstance(rules, list):
        errors.append("rules is a list")
        rules = []
    unclear = body.get("unclear", [])
    if not isinstance(unclear, list) or not all(
        isinstance(u, dict) and set(u) == {"text", "reason"} and all(_nonempty_str(v) for v in u.values())
        for u in unclear
    ):
        errors.append("unclear is a list of {\"text\": …, \"reason\": …}")
    for i, rule in enumerate(rules):
        errors.extend(_check_rule(rule, i, (scope_kind, agent_name)))
    ids = [r.get("rule_id") for r in rules if isinstance(r, dict)]
    dupes = sorted({i for i in ids if isinstance(i, str) and ids.count(i) > 1})
    if dupes:
        errors.append(f"rule_id given twice: {', '.join(dupes)}")
    if errors:
        raise WriteRefused(errors)
    return Write(scope_kind, agent_name, dict(policy), body["writer"], copy.deepcopy(rules), list(unclear))


def compose(org: Write | None, agents: list[Write]) -> dict[str, Any]:
    """The whole policy dg enforces: the organisation's rules (the shipped
    catalogue's until one is written) and every agent's."""
    policy = copy.deepcopy(catalog.load_rules_source())
    rules = org.keyed_rules() if org is not None else policy["rules"]
    for agent in sorted(agents, key=lambda w: w.agent_name):
        rules = [*rules, *agent.keyed_rules()]
    policy["rules"] = rules
    if org is not None:
        policy["version"] = f"{org.policy['name']}@{org.policy['version']}"
    return policy


def compile_composed(policy: dict[str, Any]) -> str:
    """Compile with dg's compiler; a failure is the write's refusal."""
    try:
        return compile_policy(policy, validate=True)
    except jsonschema.ValidationError as exc:
        path = "/".join(str(p) for p in exc.absolute_path)
        raise WriteRefused([f"{path or 'policy'}: {exc.message}"]) from exc
    except NotImplementedError as exc:
        raise WriteRefused([str(exc)]) from exc


# --- storage -------------------------------------------------------------------

_SELECT_SQL = (
    "SELECT scope_kind, agent_name, policy_name, policy_version, writer, rules, unclear "
    "FROM written_rules ORDER BY scope_kind DESC, agent_name"
)
_UPSERT_SQL = (
    "INSERT INTO written_rules (scope_kind, agent_name, policy_name, policy_version, writer, rules, unclear) "
    "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb) "
    "ON CONFLICT (scope_kind, agent_name) DO UPDATE SET policy_name = EXCLUDED.policy_name, "
    "policy_version = EXCLUDED.policy_version, writer = EXCLUDED.writer, rules = EXCLUDED.rules, "
    "unclear = EXCLUDED.unclear, written_at = now()"
)


def _load(tx) -> tuple[Write | None, list[Write]]:
    org, agents = None, []
    for kind, agent, name, version, writer, rules, unclear in tx.fetch_all(_SELECT_SQL):
        w = Write(kind, agent, {"name": name, "version": version}, writer, list(rules), list(unclear))
        if kind == ORGANISATION:
            org = w
        else:
            agents.append(w)
    return org, agents


def stored(scope_kind: str, agent_name: str = "") -> Write | None:
    with db.transaction() as tx:
        org, agents = _load(tx)
    if scope_kind == ORGANISATION:
        return org
    return next((a for a in agents if a.agent_name == agent_name), None)


def sentences(rule_keys: list[str]) -> list[str]:
    """The sentences of the written rules among *rule_keys*, in their order,
    each once; shipped rules have none."""
    if not any(k.startswith(("org/", "agent/")) for k in rule_keys):
        return []
    with db.transaction() as tx:
        org, agents = _load(tx)
    text = {r["rule_id"]: r["source_text"]
            for w in ([org] if org else []) + agents for r in w.keyed_rules()}
    return list(dict.fromkeys(text[k] for k in rule_keys if k in text))


# --- publishing ------------------------------------------------------------------


def _publish(rego: str, *, base_url: str | None = None) -> None:
    url = f"{base_url or config.OPA_BASE_URL}/v1/policies/{config.OPA_POLICY_ID}"
    try:
        response = httpx.put(url, content=rego.encode(), headers={"Content-Type": "text/plain"},
                             timeout=config.OPA_TIMEOUT_SECONDS)
    except httpx.HTTPError as exc:
        raise PublishFailed(f"OPA at {url} could not be reached: {exc}") from exc
    if response.status_code != 200:
        raise PublishFailed(f"OPA refused the policy ({response.status_code}): {response.text[:500]}")


def write(body: Any, *, scope_kind: str, agent_name: str = "", base_url: str | None = None) -> Write:
    """Check, compose, compile, publish and store one write (module
    docstring). Raises :class:`WriteRefused` or :class:`PublishFailed`, and
    then nothing has changed."""
    new = check_write(body, scope_kind=scope_kind, agent_name=agent_name)
    with db.transaction() as tx:
        tx.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
        org, agents = _load(tx)
        if scope_kind == ORGANISATION:
            org = new
        else:
            agents = [a for a in agents if a.agent_name != agent_name] + [new]
        rego = compile_composed(compose(org, agents))
        tx.execute(_UPSERT_SQL, (scope_kind, agent_name, new.policy["name"], new.policy["version"],
                                 new.writer, json.dumps(new.rules), json.dumps(new.unclear)))
        _publish(rego, base_url=base_url)
    return new


def publish_stored(*, base_url: str | None = None) -> str:
    """Compose, compile and publish what is stored; the compiled Rego.

    Under the writers' advisory lock, held until OPA took the policy: a write that
    commits between this read and its publish would otherwise be overwritten in OPA
    by the older policy read here (the start-up publish retries for up to a minute,
    and two API replicas start together)."""
    with db.transaction() as tx:
        tx.execute("SELECT pg_advisory_xact_lock(%s)", (_LOCK_KEY,))
        org, agents = _load(tx)
        rego = compile_composed(compose(org, agents))
        _publish(rego, base_url=base_url)
    return rego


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
