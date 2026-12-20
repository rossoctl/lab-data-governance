"""Docs-wiring guards for ``dg.sh`` as the documented deploy entry point (#185).

A deliberately SMALL set of pure-text assertions over the tracked Markdown — no
cluster, no subprocess. Their job is to catch the code/doc divergence class that
review keeps missing because the prose reads plausibly: the docs must present
``dg.sh`` with the right verb surface, cross-link the design doc + the ADRs, and
describe the shipped ``instrument`` contract: only existing, trusted Rossoctl
AuthBridge proxies are selected; explicitly named bare workloads fail before
mutation.

These match the ``pathlib`` + ``read_text`` conventions the rest of
``tests/deploy/`` uses (see ``test_dg_sh_component.py``'s ``REPO_ROOT``).
"""

from __future__ import annotations

import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[2]
README = REPO_ROOT / "README.md"
K8S_README = REPO_ROOT / "deploy" / "k8s" / "README.md"
DESIGN_DOC = REPO_ROOT / "docs" / "cli.md"
ADR_0031 = REPO_ROOT / "docs" / "adr" / "0031-non-reversible-namespace-lineage-activation.md"
ADR_0032 = REPO_ROOT / "docs" / "adr" / "0032-dg-sh-builds-on-cortex-lineage-attach-kit.md"
ADR_0033 = REPO_ROOT / "docs" / "adr" / "0033-dg-sh-vendors-lineage-attach-proxy-default-one-trace.md"


# The deploy playbook = the k8s README (the file README.md points at for "the
# full procedure"). The cross-links + the instrument/cortex notes live there.
PLAYBOOK = K8S_README


def _read(p: Path) -> str:
    assert p.is_file(), f"expected {p} to exist"
    return p.read_text()


# ---------------------------------------------------------------------------
# The cross-linked design docs exist (with the CORRECT ADR numbers — the PR
# renumbered to 0031/0032 to clear main's ADR-0030 collision).
# ---------------------------------------------------------------------------


def test_design_docs_exist() -> None:
    for p in (DESIGN_DOC, ADR_0031, ADR_0032, ADR_0033):
        assert p.is_file(), f"cross-linked design doc missing: {p}"


# ---------------------------------------------------------------------------
# dg.sh is the PRIMARY component entry point, with all THREE verbs (the review
# caught cli.md calling it "two verbs" — this pins the count in the playbook).
# ---------------------------------------------------------------------------


def test_readme_presents_dg_sh_component_install() -> None:
    text = _read(README)
    assert re.search(r"dg\.sh\s+component\s+install", text), (
        "README must present `dg.sh component install` as the install path"
    )


def test_playbook_presents_all_three_component_verbs() -> None:
    """install AND uninstall AND status via ``dg.sh component`` — the primary
    lifecycle surface (three verbs, not two)."""
    text = _read(PLAYBOOK)
    for verb in ("install", "uninstall", "status"):
        assert re.search(rf"dg\.sh\s+component\s+{verb}", text), (
            f"deploy playbook must document `dg.sh component {verb}`"
        )


# ---------------------------------------------------------------------------
# Cross-links resolve: the design doc AND both ADRs (by their real filenames).
# ---------------------------------------------------------------------------


def test_playbook_cross_links_design_doc() -> None:
    assert "cli.md" in _read(PLAYBOOK), "deploy playbook must link docs/cli.md"


def test_playbook_cross_links_the_adrs() -> None:
    """ADR-0031 and the current existing-proxy ADR-0033 are discoverable."""
    text = _read(PLAYBOOK)
    assert "0031-non-reversible-namespace-lineage-activation.md" in text, (
        "deploy playbook must link ADR-0031"
    )
    assert "0033-dg-sh-vendors-lineage-attach-proxy-default-one-trace.md" in text, (
        "deploy playbook must link ADR-0033 (the current instrument contract)"
    )


# ---------------------------------------------------------------------------
# The load-bearing guard: the playbook describes the shipped existing-proxy
# contract and does not advertise sidecar injection.
# ---------------------------------------------------------------------------


def test_playbook_documents_existing_proxy_only_contract() -> None:
    text = _read(PLAYBOOK)
    low = text.lower()
    assert "rossoctl-managed" in low
    assert "authbridge-proxy" in low
    assert "never injects or replaces a sidecar" in low
    assert "fail" in low and "closed" in low


# --- the written-policy guide's lifecycle examples (#433 review 3) -------------------------------------------


def test_the_policy_guides_lifecycle_commands_carry_the_installation_mode() -> None:
    """A lifecycle command on a Rossoctl-mode installation without --for-rossoctl is rejected before it acts, so
    each reinstall and status the guide gives carries it (with the context and namespace), as cli.md says."""
    guide = _read(REPO_ROOT / "docs" / "policy-text-rules.md")
    joined = re.sub(r"\n\s+", " ", re.sub(r"\\\n\s*", " ", guide))  # a wrapped line, a continued one
    commands = re.findall(r"\./deploy/dg\.sh component (?:reinstall|status)[^`\n]*", joined)
    assert len(commands) >= 3, commands
    for command in commands:
        for flag in ("--for-rossoctl", "--context", "--namespace"):
            assert flag in command, (flag, command)


def test_the_policy_guide_says_resolve_exists_only_with_written_policies_on() -> None:
    """`/risk/destinations/resolve` is mounted with the write routes (written policies on): the guide never promises
    an off-mode edit there, and says where one is observed."""
    guide = _read(REPO_ROOT / "docs" / "policy-text-rules.md")
    assert "`/resolve` exists only with written policies on" in guide
    assert "observe an edit in the engine's decisions" in guide


# --- the manual upgrade with kubectl apply (#433 review 5) ----------------------------------------------------


def _manual_upgrade() -> str:
    guide = _read(REPO_ROOT / "docs" / "policy-text-rules.md")
    start = guide.index("### A manual upgrade with `kubectl apply`")
    return guide[start:guide.index("\n### ", start + 1)]


def _stock_deployments() -> set[str]:
    import yaml

    return {doc["metadata"]["name"] for path in (REPO_ROOT / "deploy" / "k8s").glob("*.yaml")
            for doc in yaml.safe_load_all(path.read_text()) if doc and doc.get("kind") == "Deployment"}


def test_the_manual_upgrade_delivers_the_images_restarts_every_workload_and_verifies_replacement() -> None:
    """The released and target receiver and verdict templates are byte-identical, so an apply rolls nothing:
    the procedure delivers the images, restarts every upgraded Deployment, and checks that no pod of the previous
    release is left (by pod-template-hash, Terminating ones included); the staged alternative checks only the
    workloads it upgraded, since the old API and OPA still run then."""
    text = _manual_upgrade()
    assert "deploy/build-and-load.sh" in text and "IMAGE_TAG" in text
    assert "k rollout restart deployment/$d" in text and "k rollout status deployment/$d" in text
    assert 'pod-template-hash!=$hash' in text and "DELETING:.metadata.deletionTimestamp" in text
    assert "Terminating" in text
    listed = set(re.search(r'upgraded="([^"]+)"', text).group(1).split())
    assert listed == _stock_deployments()
    staged = text[text.index("**Or the staged alternative**"):]
    assert "every one above but `data-governance-ui` and `opa`" in staged
    assert 'upgraded="data-governance-ui opa"' in staged


def test_the_manual_upgrade_keeps_the_live_postgres_secret(monkeypatch) -> None:
    """Applying 10-postgres-secret.yaml would put the demo placeholder over generated or rotated credentials: the
    procedure leaves it out of every apply, as the installer's render leaves every Secret out."""
    import importlib
    import types

    text = _manual_upgrade()
    assert "never apply `10-postgres-secret.yaml` in an upgrade" in text
    assert '[ "${f##*/}" = 10-postgres-secret.yaml ] || k apply -f "$f"' in text
    assert "everything but `10-postgres-secret.yaml`, `40-ui.yaml`" in text
    guide = _read(REPO_ROOT / "docs" / "policy-text-rules.md")
    assert "apply everything but `40-ui.yaml`, `95-opa.yaml` and `written-policies/`" not in guide
    # The reason given holds: the installer renders no Secret from the manifests.
    monkeypatch.syspath_prepend(str(REPO_ROOT / "deploy"))
    resources = importlib.import_module("component_resources")
    args = types.SimpleNamespace(
        k8s_dir=None, namespace="data-governance", for_rossoctl=False, image_repo="localhost/dg", image_tag="t",
        gateway_namespace="gw", gateway_name="gw", ui_hostname="dg.example", collector_namespace="rossoctl-system",
        telemetry_namespace=["team1"], storage_size="1Gi", storage_class=None)
    docs, _ = resources.render(REPO_ROOT, args, "id", {}, registry_delivery=True)
    assert not [doc for doc in docs if doc["kind"] == "Secret"]
