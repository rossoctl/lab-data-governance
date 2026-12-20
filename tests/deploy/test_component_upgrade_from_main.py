"""The supported upgrade, from released dg main (alembic 0033), through the real dg.sh and the process-boundary
fake kubectl (#433 review 4).

Released main's pods predate the written-policies setting: their ``data_governance.risk.config`` has no
``WRITTEN_POLICIES``. The fake runs the installer's in-pod mode probe for real against such a module, so these
tests see what a 0033 pod would answer."""
from __future__ import annotations

import pytest

from tests.deploy.test_component_status_policy_mode import CONSUMERS, sandbox  # noqa: F401 (the fixture)

API = "data-governance-ui"
NS = "data-governance"

# What released main's config module holds of the matter: no WRITTEN_POLICIES (it imports only the standard
# library, as main's does).
MAIN_CONFIG = (
    "import os\n"
    "INTERACTION_RISK_WRITTEN_CHANNEL_NAME = os.environ.get('RISK_INTERACTION_CHANNEL', 'interaction_risk_written')\n"
)


def _as_released_main(sandbox, config: str | None = MAIN_CONFIG):
    """Turn an installed component into released main's: the consumers' pods run main's config module, and the
    API Deployment sets no RISK_WRITTEN_POLICIES (main has no dg-risk-settings)."""
    state = sandbox.state()
    for name in CONSUMERS:
        state[f"Pod/{NS}/{name}-pod"]["fakeConfig"] = config
    for container in state[f"Deployment/{NS}/{API}"]["spec"]["template"]["spec"]["containers"]:
        container["env"] = [env for env in container.get("env", []) if env["name"] != "RISK_WRITTEN_POLICIES"]
    sandbox.write(state)


def _install(sandbox):
    result = sandbox.run("component", "install", "--no-build")
    assert result.returncode == 0, result.stdout + result.stderr


def test_released_main_pods_read_as_off_so_a_plain_upgrade_proceeds(sandbox):
    _install(sandbox)
    _as_released_main(sandbox)
    result = sandbox.run("component", "reinstall", "--no-build")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "cannot read" not in result.stdout + result.stderr
    assert sandbox.state()["ConfigMap/data-governance/dg-risk-settings"]["data"]["RISK_WRITTEN_POLICIES"] == "off"


def test_a_released_main_pod_is_off_in_status_too(sandbox):
    _install(sandbox)
    _as_released_main(sandbox)
    # Status reads the running consumers' modes the same way: main's pods are off, not unreadable.
    result = sandbox.run("component", "status")
    assert "cannot read" not in result.stdout, result.stdout
    assert "written policies: off" in result.stdout, result.stdout


@pytest.mark.parametrize("damage", ["exec", "raises"])
def test_any_other_failure_of_the_probe_still_fails_the_reinstall(sandbox, damage):
    """Only the absent setting reads as off: an exec that fails, or a config module raising something else,
    leaves the mode unread, and the reinstall stops before any change."""
    _install(sandbox)
    _as_released_main(sandbox, MAIN_CONFIG if damage == "exec" else "raise RuntimeError('settings unreadable')\n")
    before = sandbox.state()
    result = sandbox.run("component", "reinstall", "--no-build", **({"FAIL_MODE_EXEC": "1"} if damage == "exec" else {}))
    said = result.stdout + result.stderr
    assert result.returncode != 0, said
    assert "cannot read the running" in said and "--written-policies on|off" in said, said
    assert ("unable to upgrade connection" if damage == "exec" else "settings unreadable") in said, said
    assert sandbox.state() == before, "refused before any change"
