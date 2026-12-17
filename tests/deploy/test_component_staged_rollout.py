"""The installer stages its rollout so no written policy is accepted while a released decision writer or verdict
reader still runs (#433 review 4, 1).

A released dg main (0033) leg-ready pod writes its records with no rule origins, which the new readers take for
the operator's, and a released verdict replica answers a written rule's soft outcome raw. So the API, the only
component that publishes (and accepts) written policies, and OPA's written-mode configuration are applied only
after every other workload rolled out and no pod of an old ReplicaSet is left, Terminating ones included. Drives
the real dg.sh against the process-boundary fake kubectl, which keeps ReplicaSets and pod-template hashes."""
from __future__ import annotations

import json

import pytest

from tests.deploy.test_component_status_policy_mode import sandbox  # noqa: F401 (the fixture)
from tests.deploy.test_component_upgrade_from_main import _as_released_main

NS = "data-governance"
API, OPA = "data-governance-ui", "opa"
# The decision writer (the only caller of the engine's compute), the verdict reader, and the alerts processor,
# which reads the records' outcomes too.
DRAINED = ("data-governance-leg-ready", "data-governance-verdict", "data-governance-risk-alerts")


def _calls(sandbox) -> list[dict]:
    return [json.loads(line) for line in sandbox.call_log.read_text().splitlines()]


def _released_pods_terminating(sandbox, *, stuck: str | None = None) -> None:
    """Beside each drained workload's pod, a released (0033) pod still Terminating, in its grace period: an old
    ReplicaSet's, which ``rollout status`` no longer counts. *stuck*'s never goes."""
    state = sandbox.state()
    for name in DRAINED:
        pod = json.loads(json.dumps(state[f"Pod/{NS}/{name}-pod"]))
        pod["metadata"]["name"] = f"{name}-0033"
        pod["metadata"]["labels"]["pod-template-hash"] = "released0033"
        pod["metadata"]["deletionTimestamp"] = "2026-12-17T00:00:00Z"
        pod["fakeStuck"] = name == stuck
        state[f"Pod/{NS}/{name}-0033"] = pod
    sandbox.write(state)


def _upgrade_from_main(sandbox, *, stuck: str | None = None, **env):
    install = sandbox.run("component", "install", "--no-build")
    assert install.returncode == 0, install.stdout + install.stderr
    _as_released_main(sandbox)
    _released_pods_terminating(sandbox, stuck=stuck)
    start = len(_calls(sandbox))
    result = sandbox.run("component", "reinstall", "--no-build", "--written-policies", "on", "--timeout", "5", **env)
    return result, _calls(sandbox)[start:]


def _applied(call: dict) -> list[str]:
    return call.get("applied", [])


def _first(calls, test) -> int:
    return next(index for index, call in enumerate(calls) if test(call))


def test_the_api_and_opa_are_applied_only_after_the_released_consumers_are_gone(sandbox):
    result, calls = _upgrade_from_main(sandbox)
    assert result.returncode == 0, result.stdout + result.stderr
    api = _first(calls, lambda c: f"Deployment/{API}" in _applied(c))
    opa = _first(calls, lambda c: f"Deployment/{OPA}" in _applied(c))
    for name in DRAINED:
        applied = _first(calls, lambda c: f"Deployment/{name}" in _applied(c))
        status = max(i for i, c in enumerate(calls) if c["args"][:3] == ["rollout", "status", f"deployment/{name}"])
        drained = _first(calls, lambda c: c["args"][:2] == ["wait", "--for=delete"] and f"pod/{name}-0033" in c["args"])
        assert applied < status < drained < min(api, opa), (name, applied, status, drained, api, opa)
        assert f"Pod/{NS}/{name}-0033" not in sandbox.state()
    # Applied together, after the drain, the API and OPA come up in the written mode.
    assert api == opa
    assert "stored policy" in result.stdout


def test_a_fresh_install_has_nothing_to_drain(sandbox):
    result = sandbox.run("component", "install", "--no-build")
    assert result.returncode == 0, result.stdout + result.stderr
    calls = _calls(sandbox)
    assert not [c for c in calls if c["args"][0] == "wait"]
    api = _first(calls, lambda c: f"Deployment/{API}" in _applied(c))
    for name in DRAINED:
        status = _first(calls, lambda c: c["args"][:3] == ["rollout", "status", f"deployment/{name}"])
        assert status < api


@pytest.mark.parametrize("failure", ["rollout", "old pod"])
def test_a_consumer_that_does_not_finish_rolling_out_keeps_the_api_unapplied(sandbox, failure):
    name = "data-governance-leg-ready"
    if failure == "rollout":
        result, calls = _upgrade_from_main(sandbox, FAIL_ROLLOUT=name)
    else:
        result, calls = _upgrade_from_main(sandbox, stuck=name)
    said = result.stdout + result.stderr
    assert result.returncode != 0, said
    assert not [c for c in calls if f"Deployment/{API}" in _applied(c) or f"Deployment/{OPA}" in _applied(c)], said
    assert f"deployment/{name}" in said and "The API and OPA were not applied" in said, said
    if failure == "old pod":
        assert f"pod/{name}-0033" in said, said
    status = sandbox.run("component", "status")
    assert "state=failed" in status.stdout, status.stdout
