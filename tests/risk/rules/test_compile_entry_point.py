"""dg's compile_bundle() with no path compiles dg's configured catalogue (#420 review 5, 4)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_E2E = Path(__file__).resolve().parents[2] / "live" / "catalog_e2e.json"


def test_with_rules_source_set_the_default_compile_is_the_configured_catalogues() -> None:
    """As at a2b00cf: with ``RISK_RULES_SOURCE`` set, ``compile_bundle()`` compiles that file, the catalogue dg's
    reader serves, never sentry's packaged one."""
    script = (
        "import sys; from data_governance.risk.rules import catalog, compile; "
        "from sentry.data_rules.compile import compile_bundle as packaged; "
        "default, explicit = compile.compile_bundle(), compile.compile_bundle(sys.argv[1]); "
        "assert catalog.bundle_version() == '1.0.0-e2e', catalog.bundle_version(); "
        "assert default == explicit, 'the default compile is not the configured file'; "
        "assert default != packaged(), 'the e2e catalogue compiles as the packaged one'; "
        "print('ok')"
    )
    env = {**os.environ, "RISK_RULES_SOURCE": str(_E2E)}
    done = subprocess.run([sys.executable, "-c", script, str(_E2E)], env=env, capture_output=True, text=True,
                          timeout=120)
    assert done.returncode == 0 and done.stdout.strip() == "ok", done.stderr


def test_the_default_compile_follows_the_reader_and_reload(monkeypatch) -> None:
    from sentry.data_rules.compile import compile_bundle as packaged

    from data_governance.risk.rules import catalog, compile

    monkeypatch.setattr(catalog, "_RULES_SOURCE", None)
    compile.reload()
    assert compile.compile_bundle() == packaged()
    monkeypatch.setattr(catalog, "_RULES_SOURCE", _E2E)
    assert compile.compile_bundle() == compile.compile_bundle(_E2E)
