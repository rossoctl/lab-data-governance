"""``uninstall --keep-data`` then a reinstall brings the installation back on its retained data.

The uninstall deletes each workload; Kubernetes' garbage collection removes what it owned (a Deployment's
ReplicaSets and their pods), which the fake kubectl does too, so the reinstall finds no earlier revision to tell
apart from the new one. Drives the real dg.sh against the process-boundary fake kubectl."""
from tests.deploy.test_component_omitted_decision_workload import NS, _released
from tests.deploy.test_component_status_policy_mode import sandbox  # noqa: F401 (the fixture)


def _ok(result):
    assert result.returncode == 0, result.stdout + result.stderr


def test_a_keep_data_uninstall_then_reinstall_proceeds(sandbox):
    _ok(sandbox.run("component", "install", "--no-build"))
    _ok(sandbox.run("component", "uninstall", "--keep-data"))
    _ok(sandbox.run("component", "reinstall", "--no-build", "--timeout", "5"))


def test_a_keep_data_reinstall_after_written_policies_on_proceeds(sandbox):
    _released(sandbox)
    _ok(sandbox.run("component", "reinstall", "--no-build", "--written-policies", "on", "--timeout", "5"))
    _ok(sandbox.run("component", "uninstall", "--keep-data"))
    # Nothing of the deleted workloads is left: not their ReplicaSets, not their pods.
    assert not [k for k in sandbox.state() if k.startswith((f"ReplicaSet/{NS}/", f"Pod/{NS}/", f"Deployment/{NS}/"))]
    _ok(sandbox.run("component", "reinstall", "--no-build", "--timeout", "5"))
