"""Kubernetes storage quantities survive API serialization without resizing."""
from __future__ import annotations

import importlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def component(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    return importlib.import_module("component")


@pytest.mark.parametrize("requested,serialized", [
    ("10240Mi", "10Gi"), ("1024Ki", "1Mi"), ("1000M", "1G"),
    ("1000", "1k"), ("1e6", "1M"), ("1E", "1e18"), ("1m", "0.001"),
])
def test_storage_capacity_is_independent_of_quantity_spelling(component, requested, serialized):
    assert component.storage_bytes(requested) == component.storage_bytes(serialized)


def test_storage_capacity_distinguishes_binary_decimal_and_changed_sizes(component):
    assert component.storage_bytes("1Ki") != component.storage_bytes("1k")
    assert component.storage_bytes("10Gi") != component.storage_bytes("20Gi")


def test_invalid_live_storage_quantity_reports_an_actionable_failure(component):
    with pytest.raises(component.InstallError, match="invalid Kubernetes storage quantity"):
        component.storage_bytes("10X")
