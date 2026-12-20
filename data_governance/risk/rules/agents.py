"""How dg names an agent in a policy: its verified workload identity, ``namespace/name`` (#419's review, S2).

An agent's policy scope and a rule's ``unless.processing_agents`` name agents; the risk engine names a flow's
processing agents. Both must name one workload the same way, and two same-named workloads in two namespaces never
alike: an agent is its pod's verified identity, the sidecar's ``lineage.self.namespace`` and ``lineage.self.id``.

- **Presented** (the write API's answers, the UI, the docs): ``namespace/name``. The write API takes it, and
  the stored form, ``namespace:name`` (sentry's, which a split's output names), alike (#420 review 4, 8).
- **Stored and matched** (``written_rules.agent_name``, the composed rules, the engine's ``processing_agents``):
  ``namespace:name`` (:data:`SEPARATOR`). sentry's agent names take a bare name or ``<namespace>:<name>``
  (s-and-p-team/sentry#24), and no bare name ever held a ``:``, so a name stored before #419 (``qa-bot``, or a
  dotted ``team.bot``) can never equal a workload identity; the form also keeps dg's ``agent/<agent>/<rule_id>``
  keys, which a ``/`` would break.
- **An agent with no verified identity** (a callee named by its ``peer.host`` because no echo of it was seen, or a
  pod whose producer reports no namespace) is :data:`UNKNOWN_AGENT`, a name no policy can write: no agent-scoped
  rule nor exemption applies to it, while a rule about any agent still does.
- **A policy stored under a bare agent name** (before #419: any name without a ``:``) names no workload identity,
  so it matches no agent until it is written again (it fails closed); :func:`bare_names` finds them for the
  start-up log.
"""

from __future__ import annotations

import re
from typing import Any

__all__ = ["SEPARATOR", "UNKNOWN_AGENT", "AgentNameRefused", "identity", "service_identity", "stored",
           "presented", "stored_body", "presented_body", "bare_names", "catalogue_bare_names"]

#: Between the namespace and the name in a stored agent name. The one place the encoding is chosen.
SEPARATOR = ":"

#: The processing agent a flow names for an agent with no verified identity. Not a name a write can give
#: (:func:`stored` refuses it), so no policy names it.
UNKNOWN_AGENT = "(unknown)"

_NAMESPACE = re.compile(r"[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?")
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class AgentNameRefused(ValueError):
    """An agent named otherwise than ``namespace/name`` or ``namespace:name``."""


def identity(namespace: Any, name: Any) -> str:
    """The stored name of a pod with this verified identity, or :data:`UNKNOWN_AGENT`."""
    if isinstance(namespace, str) and _NAMESPACE.fullmatch(namespace) and isinstance(name, str) and _NAME.fullmatch(name):
        return f"{namespace}{SEPARATOR}{name}"
    return UNKNOWN_AGENT


# An in-cluster Service host, each with an optional trailing dot and port: <service>.<namespace>.svc, or
# .svc.cluster.local; <service>.<namespace>; or <service> alone, in the caller's own namespace.
_LABEL = r"[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?"
_PORT = r"\.?(:[0-9]{1,5})?"
_SERVICE_HOST = re.compile(rf"(?P<service>{_LABEL})\.(?P<namespace>{_LABEL})\.svc(\.cluster\.local)?{_PORT}")
_SERVICE_NAMESPACE_HOST = re.compile(rf"(?P<service>{_LABEL})\.(?P<namespace>{_LABEL}){_PORT}")
_SERVICE_ONLY_HOST = re.compile(rf"(?P<service>{_LABEL}){_PORT}")


def service_identity(host: Any, caller_namespace: Any = None) -> str | None:
    """The agent an in-cluster destination host names, ``namespace:name`` (the Service's name
    taken as its workload's), or ``None`` for any other host. It is the host the caller sent to,
    not an identity the callee proved: the engine applies only that agent's restrictive rules
    with it, never its exemptions (data_governance/risk/engine/evidence.py).

    Every spelling Kubernetes DNS resolves for a Service (#419's re-review), each with an optional
    port: ``<service>.<namespace>.svc`` and ``.svc.cluster.local``; ``<service>.<namespace>``;
    and the short ``<service>``, in *caller_namespace*, the caller's verified namespace (``None``
    when it has none: a short name then names no agent).

    The two shorter spellings also match hosts outside the cluster (``github.com`` reads as
    Service ``github`` in namespace ``com``; ``localhost`` as Service ``localhost``). That is
    fail-safe: a stand-in only ever adds the restrictive rules of the agent it names (the engine
    keeps the stricter of the two answers, and the stand-in never meets an exemption), so a false
    match can refuse more, never allow more, and only when an agent of that name has a policy."""
    if not isinstance(host, str):
        return None
    host = host.strip().lower()
    found = _SERVICE_HOST.fullmatch(host) or _SERVICE_NAMESPACE_HOST.fullmatch(host)
    if found is not None:
        namespace, service = found["namespace"], found["service"]
    else:
        found = _SERVICE_ONLY_HOST.fullmatch(host)
        if found is None or not isinstance(caller_namespace, str):
            return None
        namespace, service = caller_namespace, found["service"]
    named = identity(namespace, service)
    return None if named == UNKNOWN_AGENT else named


def stored(agent: Any) -> str:
    """An agent named over HTTP as it is stored, ``namespace:name``: ``namespace/name`` (the form the API
    shows) or ``namespace:name`` itself (sentry's form, as stored; #420 review 4, 8). :class:`AgentNameRefused`
    for anything else."""
    if isinstance(agent, str):
        for separator, other in (("/", SEPARATOR), (SEPARATOR, "/")):
            if agent.count(separator) == 1 and other not in agent:
                namespace, name = agent.split(separator)
                found = identity(namespace, name)
                if found != UNKNOWN_AGENT:
                    return found
    raise AgentNameRefused(
        f"agent {str(agent)[:200]!r} is not namespace/name or namespace:name (a Kubernetes namespace, '/' or ':', "
        "the workload's name)")


def presented(agent: str) -> str:
    """A stored name as the API presents it: ``namespace:name`` as ``namespace/name``. A bare name stored before
    #419 has no ``:`` and is shown as it is."""
    namespace, dot, name = agent.partition(SEPARATOR)
    return f"{namespace}/{name}" if dot and _NAMESPACE.fullmatch(namespace) else agent


def _map_agents(body: dict[str, Any], to: Any, errors: list[str] | None) -> dict[str, Any]:
    """*body* (a write, or a stored form) with every agent it names passed through *to*: the scope's
    ``processing_agents``, and each rule's ``processing_agents[].agent_name`` and ``unless.processing_agents``."""

    def each(value: Any, where: str) -> Any:
        try:
            return to(value)
        except AgentNameRefused as exc:
            if errors is not None:
                errors.append(f"{where}: {exc}")
            return value

    out = dict(body)
    scope = body.get("scope")
    if isinstance(scope, dict) and isinstance(scope.get("processing_agents"), list):
        out["scope"] = {**scope, "processing_agents": [each(a, "scope.processing_agents")
                                                       for a in scope["processing_agents"]]}
    rules = body.get("rules")
    if isinstance(rules, list):
        mapped = []
        for i, rule in enumerate(rules):
            if not isinstance(rule, dict):
                mapped.append(rule)
                continue
            rule = dict(rule)
            agents = rule.get("processing_agents")
            if isinstance(agents, list):
                rule["processing_agents"] = [
                    {**a, "agent_name": each(a.get("agent_name"), f"rules[{i}].processing_agents")}
                    if isinstance(a, dict) and "agent_name" in a else a
                    for a in agents
                ]
            unless = rule.get("unless")
            if isinstance(unless, dict) and isinstance(unless.get("processing_agents"), list):
                rule["unless"] = {**unless, "processing_agents": [
                    each(a, f"rules[{i}].unless.processing_agents") for a in unless["processing_agents"]]}
            mapped.append(rule)
        out["rules"] = mapped
    return out


def stored_body(body: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """A write's body with each agent it names as stored; the refusals, one per agent not ``namespace/name``."""
    errors: list[str] = []
    return _map_agents(body, stored, errors), errors


def presented_body(body: dict[str, Any]) -> dict[str, Any]:
    """A write's answer or stored form with each agent it names as the API presents it."""
    return _map_agents(body, presented, None)


def bare_names(rows: list[tuple[str, str, Any]]) -> list[str]:
    """The agent names in *rows* (``written_rules``' scope_kind, agent_name, rules) that are no
    workload identity (no ``:``): an agent's scope, or a rule's ``unless.processing_agents``, written before #419."""
    found: list[str] = []

    def bare(name: Any) -> bool:
        return isinstance(name, str) and SEPARATOR not in name

    for kind, agent_name, rules in rows:
        if kind == "agent" and bare(agent_name):
            found.append(agent_name)
        for rule in rules if isinstance(rules, list) else []:
            unless = rule.get("unless") if isinstance(rule, dict) else None
            names = unless.get("processing_agents") if isinstance(unless, dict) else None
            found.extend(name for name in names or [] if bare(name))
    return sorted(set(found))


def catalogue_bare_names(source: Any) -> list[str]:
    """The agent names in an operator's catalogue envelope (*source*: ``RISK_RULES_SOURCE``'s JSON, or the
    shipped one) that are no workload identity (no ``:``): a rule's ``processing_agents[].agent_name`` or
    ``unless.processing_agents[]``. The engine names a flow's agents ``namespace:name`` with written policies
    off or on, so such a condition compiles and silently matches no agent (#420 review 5, 12)."""
    found: list[str] = []
    rules = source.get("rules") if isinstance(source, dict) else None
    for rule in rules if isinstance(rules, list) else []:
        if not isinstance(rule, dict):
            continue
        for agent in rule.get("processing_agents") or []:
            name = agent.get("agent_name") if isinstance(agent, dict) else None
            if isinstance(name, str) and SEPARATOR not in name:
                found.append(name)
        unless = rule.get("unless")
        names = unless.get("processing_agents") if isinstance(unless, dict) else None
        found.extend(n for n in names or [] if isinstance(n, str) and SEPARATOR not in n)
    return sorted(set(found))
