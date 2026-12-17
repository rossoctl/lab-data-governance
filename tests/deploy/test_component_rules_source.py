"""The installer publishes the operator's edited catalogue (``--rules-source``), never sentry's shipped one in its
place (#433 review, 10). Drives the real dg.sh against the fake kubectl; binds 127.0.0.1, so it runs on macOS."""
from __future__ import annotations

import hashlib
import json
from importlib import resources
from pathlib import Path

from sentry.data_rules.compile import compile_bundle

from .test_component_status_policy_mode import _install, sandbox  # noqa: F401  (a fixture)

ROOT = Path(__file__).resolve().parents[2]
OPA_POLICY = "ConfigMap/data-governance/opa-policy"
SHIPPED = Path(str(resources.files("sentry.data") / "rules_source.json"))


def _edited(tmp_path: Path) -> Path:
    """The operator's copy of the shipped catalogue, one rule's explanation edited."""
    catalogue = json.loads(SHIPPED.read_text())
    catalogue["rules"][0]["rule_decision"]["explanation"] = "The operator's edited explanation."
    path = tmp_path / "operator-catalogue.json"
    path.write_text(json.dumps(catalogue, indent=2))
    return path


def _published(sandbox) -> tuple[str, str]:
    data = sandbox.state()[OPA_POLICY]["data"]
    return data["rules_source.json"], data["data_governance.rego"]


def test_an_install_with_the_operators_catalogue_publishes_it_and_a_reinstall_keeps_it(sandbox, tmp_path):
    edited = _edited(tmp_path)
    _install(sandbox, DG_RULES_SOURCE=str(edited))
    source, rego = _published(sandbox)
    assert source == edited.read_text() and rego.strip() == compile_bundle(edited).strip()
    status = sandbox.run("component", "status")
    assert status.returncode == 0 and "drift" not in status.stdout, status.stdout + status.stderr

    # A reinstall with no option keeps the recorded catalogue, never sentry's shipped one in its place, and a
    # further edit of the operator's file is what it publishes.
    catalogue = json.loads(edited.read_text())
    catalogue["rules"][0]["rule_decision"]["explanation"] = "Edited again."
    edited.write_text(json.dumps(catalogue))
    result = sandbox.run("component", "reinstall", "--no-build")
    assert result.returncode == 0, result.stdout + result.stderr
    source, rego = _published(sandbox)
    assert source == edited.read_text() and "Edited again." in rego
    assert hashlib.sha256(rego.strip().encode()).hexdigest() == json.loads(
        sandbox.state()["ConfigMap/data-governance/dg-installation"]["data"]["installation.json"]
    )["policy_sha256"]

    # 'shipped' restores sentry's.
    result = sandbox.run("component", "reinstall", "--no-build", "--rules-source", "shipped")
    assert result.returncode == 0, result.stdout + result.stderr
    assert _published(sandbox)[0] == SHIPPED.read_text()


def test_a_missing_or_invalid_catalogue_fails_before_any_change(sandbox, tmp_path):
    for bad, said in ((tmp_path / "gone.json", "is not a readable file"), (tmp_path / "bad.json", "does not compile")):
        if bad.name == "bad.json":
            bad.write_text('{"rules": "not rules"}')
        result = sandbox.run("component", "install", "--no-build", DG_RULES_SOURCE=str(bad))
        assert result.returncode != 0 and said in result.stdout + result.stderr, result.stdout + result.stderr
        assert OPA_POLICY not in sandbox.state()


def test_the_configmap_compiles_and_carries_one_read_of_the_catalogue(tmp_path, monkeypatch):
    """#433 review 2, 4: policy() reads the operator's catalogue once. Every later open of the file gives another
    valid catalogue, and the ConfigMap's rules_source.json still compiles to its bundled module."""
    import importlib

    from sentry.data_rules.rego import compile_policy

    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    component = importlib.import_module("component")
    first, second = _edited(tmp_path), tmp_path / "second.json"
    catalogue = json.loads(first.read_text())
    catalogue["rules"][0]["rule_decision"]["explanation"] = "A second catalogue, swapped in after the first read."
    second.write_text(json.dumps(catalogue))
    opened = []
    real_open = Path.open

    def swapping_open(self, *args, **kwargs):
        if Path(self) == first:
            opened.append(1)
            return real_open(first if len(opened) == 1 else second, *args, **kwargs)
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", swapping_open)
    doc, digest = component.policy(ROOT, "inst", "data-governance", str(first))
    data = doc["data"]
    assert compile_policy(json.loads(data["rules_source.json"]), validate=True).strip() == data["data_governance.rego"].strip()
    assert hashlib.sha256(data["data_governance.rego"].strip().encode()).hexdigest() == digest
    assert len(opened) == 1


def test_a_catalogue_stating_a_written_origin_is_refused_before_any_change(tmp_path, monkeypatch):
    """overnight r1, 1: an operator's catalogue cannot state a rule's origin; one stating rule_origin "written"
    (here on a qualified id over 185 characters) does not compile into opa-policy."""
    import importlib

    import pytest

    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    component = importlib.import_module("component")
    catalogue = json.loads(SHIPPED.read_text())
    catalogue["rules"][0]["rule_id"] = "agent/team1:" + "q" * 180 + "/R1"
    catalogue["rules"][0]["rule_origin"] = "written"
    stating = tmp_path / "stating.json"
    stating.write_text(json.dumps(catalogue))
    with pytest.raises(component.InstallError, match=r"does not compile: rules/0/rule_origin: an operator's catalogue"):
        component.policy(ROOT, "inst", "data-governance", str(stating))
    catalogue["rules"][0]["rule_origin"] = "operator"
    stating.write_text(json.dumps(catalogue))
    assert component.policy(ROOT, "inst", "data-governance", str(stating))[0]["data"]["rules_source.json"]


def test_a_catalogue_whose_root_is_not_an_object_is_refused(tmp_path, monkeypatch):
    """#433 review 3, P2: a top-level array of the envelope's key/value pairs would compile as the object it converts
    to, while rules_source.json carried the array the catalogue readers refuse: refused before any coercion."""
    import importlib

    import pytest

    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    component = importlib.import_module("component")
    pairs = tmp_path / "pairs.json"
    pairs.write_text(json.dumps(list(json.loads(SHIPPED.read_text()).items())))
    with pytest.raises(component.InstallError, match="does not compile: its root is not a JSON object"):
        component.policy(ROOT, "inst", "data-governance", str(pairs))
