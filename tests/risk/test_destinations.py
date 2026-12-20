"""dg's destination catalogue: sentry's catalogue on dg's settings (issue #394).

The catalogue itself (which entry decides, who may write what, the flow it fills)
moved to sentry with its tests (``tests/data_rules/test_destinations.py``,
s-and-p-team/sentry#13). What stays in dg is where the operator's entries come
from: ``RISK_INTERNAL_URL_WHITELIST_PATTERNS`` becomes internal operator entries,
and the engine's fingerprint follows what they resolve to. The API that writes
entries is tested in ``tests/risk/api/test_destination_routes.py``.
"""

from __future__ import annotations

import pytest
from sentry.data_rules import opa_input as oi

from data_governance.risk import config, destinations


def test_whitelist_patterns_become_internal_operator_entries():
    catalogue = destinations.default_catalogue(whitelist=["*.corp.internal", "10.96.0.0/16"])
    assert catalogue.resolve("svc.corp.internal").destination_fields() == {
        "data_destination_types": ["unknown"],
        "data_destination_categories": ["internal"],
        "data_destination_trust_level": "UNKNOWN",
        "data_destination_trust_level_category": "UNTRUSTED",
    }
    assert catalogue.resolve("10.96.3.4").category == "internal"
    assert catalogue.resolve("10.97.3.4").category == "external"


def test_the_setting_is_the_default_whitelist(monkeypatch):
    monkeypatch.setattr(config, "INTERNAL_URL_WHITELIST_PATTERNS", ["*.corp.internal"])
    assert destinations.default_catalogue().resolve("svc.corp.internal").category == "internal"
    monkeypatch.setattr(config, "INTERNAL_URL_WHITELIST_PATTERNS", [])
    assert destinations.default_catalogue().resolve("svc.corp.internal").category == "external"


def test_fingerprint_tracks_derived_whitelist_categories_not_pattern_spelling(monkeypatch):
    anchor = oi.AnchorFacts(direction="outbound", self_id="review-agent",
                            peer_host="outside.example.test", url_scheme="https")
    legs = [oi.LegEvidence(leg_type="request", payload_hash="h1")]

    def fingerprint(patterns):
        monkeypatch.setattr(config, "INTERNAL_URL_WHITELIST_PATTERNS", patterns)
        return oi.fingerprint(legs, {}, anchor, catalogue=destinations.default_catalogue())

    external = fingerprint([])
    internal = fingerprint(["*.example.test"])
    equivalent_internal = fingerprint(["outside.example.test"])
    assert external != internal
    assert internal == equivalent_internal


@pytest.mark.parametrize("attribute,roles", [
    (["tester", "developer", "tester", " "], ("developer", "tester")),
    ("tester, developer", ("developer", "tester")),
    ("", None), ([], None), (None, None), (7, None),
])
def test_the_roles_attribute_reads_as_a_sorted_set(attribute, roles):
    from data_governance.risk.engine.evidence import _roles_or_none

    assert _roles_or_none(attribute) == roles


_EDIT_SCRIPT = """
import json, os, sys, time
from pathlib import Path
if os.environ.get("DSN"):
    from data_governance import db
    db.configure(os.environ["DSN"], min_size=0, max_size=1)
from data_governance.risk import destinations
path = Path(os.environ["RISK_DESTINATIONS_SOURCE"])
def types():
    return list(destinations.current().resolve("repo.example").entry.data_destination_types)
first = types()
edit = ('"github"', '"slack"')
if os.environ.get("FREEZE_STAT"):
    # Every stat of the file answers as before the edit, which keeps its size (#433 review 2, 3).
    import sentry.store.catalogue as live
    frozen, real_stat = path.stat(), os.stat
    live.os.stat = lambda p, *a, **k: frozen if os.fspath(p) == str(path) else real_stat(p, *a, **k)
    edit = ('"github"', '"slack" ')
path.write_text(path.read_text().replace(*edit))
held = types()
time.sleep(float(os.environ["RISK_DESTINATIONS_TTL_SECONDS"]) + 0.2)
print(json.dumps([first, held, types()]))
"""


def _entry_file(tmp_path):
    import json

    path = tmp_path / "destinations.json"
    path.write_text(json.dumps({"entries": [{
        "host_pattern": "repo.example", "data_destination_types": ["github"], "data_destination_category": "external",
        "data_destination_trust_level": "UNTRUSTED_EXTERNAL"}]}))
    return path


def _edited(tmp_path, written: str, dsn: str = "", **extra: str) -> list:
    import json
    import os
    import subprocess
    import sys

    env = {**os.environ, "RISK_DESTINATIONS_SOURCE": str(_entry_file(tmp_path)), "RISK_DESTINATIONS_TTL_SECONDS": "0.5",
           "RISK_WRITTEN_POLICIES": written, "DSN": dsn, **extra}
    done = subprocess.run([sys.executable, "-c", _EDIT_SCRIPT], env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_an_edit_of_the_operators_file_reaches_current_after_the_ttl_with_written_policies_off(tmp_path):
    """#420 review 5, 11: as at a2b00cf, the operator's file is read again when the catalogue's TTL expires: an
    entry edited from github to slack is slack after the TTL, and github until then."""
    assert _edited(tmp_path, "off") == [["github"], ["github"], ["slack"]]


def test_an_edit_of_the_operators_file_reaches_current_after_the_ttl_with_written_policies_on(tmp_path, migrated_dsn):
    assert _edited(tmp_path, "on", migrated_dsn) == [["github"], ["github"], ["slack"]]


def test_an_edit_the_files_stat_does_not_show_reaches_current_after_the_ttl(tmp_path):
    """#433 review 2, 3: the edit keeps the file's size, and every stat of it answers as before (rapid same-size
    edits can keep its inode, size, mtime and ctime on Linux): sentry's catalogue compares the content, so the edit
    is read after the TTL all the same."""
    assert _edited(tmp_path, "off", FREEZE_STAT="1") == [["github"], ["github"], ["slack"]]
