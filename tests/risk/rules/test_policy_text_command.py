"""The documented checker command, ``python -m data_governance.risk.rules.policy_text`` (#420's re-review, 11):
it evaluates the scenarios and exits non-zero unless every one passed."""

from __future__ import annotations

import json
import subprocess
import sys
from importlib import resources
from pathlib import Path

from sentry.data_rules import policy_text

# The scenarios the pinned sentry ships (#433 review, 7), as a file the command reads.
FIXTURE = Path(str(resources.files("sentry.data") / policy_text.SCENARIOS))


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "data_governance.risk.rules.policy_text", *args],
                          capture_output=True, text=True, timeout=120)


def test_the_expected_outputs_pass(tmp_path) -> None:
    scenarios = json.loads(FIXTURE.read_text())["scenarios"]
    outputs = tmp_path / "outputs.json"
    outputs.write_text(json.dumps({str(s["id"]): {"scope": s["scope"], "rules": s["expected_rules"],
                                                  "unclear": s["expected_unclear"]} for s in scenarios}))
    done = _run(str(FIXTURE), str(outputs))
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.strip().endswith("46 passed, 0 failed")


def test_missing_inputs_fail(tmp_path) -> None:
    missing = str(tmp_path / "missing.json")
    assert _run(missing, missing).returncode == 2
    assert _run(str(FIXTURE), missing).returncode == 2
    assert _run().returncode == 2


def test_a_failing_scenario_fails(tmp_path) -> None:
    outputs = tmp_path / "outputs.json"
    outputs.write_text("{}")
    done = _run(str(FIXTURE), str(outputs))
    assert done.returncode == 1 and "0 passed, 46 failed" in done.stdout
