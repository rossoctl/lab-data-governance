"""dg's served catalogue: ``RISK_RULES_SOURCE`` picks the file (issue #107).

The catalogue reader (loading, the §6.5 views, filtering, sorting, memoization) moved
to sentry with its tests (``tests/data_rules/test_catalog.py``, s-and-p-team/sentry#13).
What stays in dg is which file it reads: ``RISK_RULES_SOURCE`` when set, else sentry's
shipped catalogue.
"""

from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest
from sentry import vocabulary

from data_governance.risk import config
from data_governance.risk.rules import catalog

_FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _reset_cache():
    """Every test starts and ends with a clean memo, regardless of outcome."""
    catalog.reload()
    yield
    catalog.reload()


@pytest.fixture
def import_with_rules_source():
    """Re-import ``config`` and ``catalog`` with ``RISK_RULES_SOURCE`` set (or
    unset for ``None``), the way the API process sees it at startup; the
    env var and both modules are restored afterwards."""
    saved = os.environ.get("RISK_RULES_SOURCE")

    def _import(value: str | None):
        if value is None:
            os.environ.pop("RISK_RULES_SOURCE", None)
        else:
            os.environ["RISK_RULES_SOURCE"] = value
        importlib.reload(config)
        importlib.reload(catalog)

    yield _import
    _import(saved)


def test_unset_setting_serves_the_shipped_catalogue(import_with_rules_source):
    import_with_rules_source(None)
    assert catalog.rules_source() is None
    assert catalog.load_rules_source() == vocabulary.shipped_rules()
    assert catalog.bundle_version() == "1.0.0"


def test_setting_selects_the_served_file(import_with_rules_source):
    import_with_rules_source(str(_FIXTURES / "catalog_minimal.json"))
    assert catalog.rules_source() == _FIXTURES / "catalog_minimal.json"
    assert [r["rule_id"] for r in catalog.list_rules()] == ["FX-001", "FX-002"]


def test_a_missing_file_names_the_setting(import_with_rules_source, tmp_path):
    import_with_rules_source(str(tmp_path / "absent.json"))
    with pytest.raises(catalog.CatalogUnavailable, match="RISK_RULES_SOURCE points there"):
        catalog.list_rules()
