"""Compile a rule catalogue into the Rego bundle OPA serves.

The compiler moved to :mod:`sentry.data_rules.compile` (s-and-p-team/sentry#13). What stays
in dg is which catalogue a call with no path compiles: dg's configured one
(``RISK_RULES_SOURCE``, as :func:`catalog.rules_source` selects it, else sentry's shipped
catalogue), as this function did before the move (#420 review 5, 4), so the module it
compiles is the one dg's reader serves. With a path it is sentry's ``compile_bundle``.
Patch sentry's compiler on :mod:`sentry.data_rules.compile`, not here.
"""

from __future__ import annotations

import functools
import os
from pathlib import Path

from sentry.data_rules import compile as _compile
from sentry.data_rules.rego import compile_policy

from data_governance.risk.rules import catalog

__all__ = ["compile_bundle", "reload"]


@functools.lru_cache(maxsize=4)
def _configured_bundle(source: Path | None) -> str:
    """The catalogue at *source* (dg's reader's), compiled, memoized for the process lifetime
    like the catalogue read itself."""
    return compile_policy(catalog.load_rules_source())


def compile_bundle(path: str | os.PathLike[str] | None = None) -> str:
    """Compile a rule catalogue to the Rego module OPA serves.

    With no *path*, dg's configured catalogue (:func:`catalog.load_rules_source`:
    ``RISK_RULES_SOURCE``, else the shipped one), memoized; :func:`reload` drops it. With a
    *path*, sentry's :func:`sentry.data_rules.compile.compile_bundle` of that file (validated,
    never memoized)."""
    if path is None:
        return _configured_bundle(catalog.rules_source())
    return _compile.compile_bundle(path)


def reload() -> None:
    """Clear this module's compiled bundles and sentry's (:func:`sentry.data_rules.compile.reload`,
    which also clears the catalogue's memo), so the next :func:`compile_bundle` reads afresh."""
    _configured_bundle.cache_clear()
    _compile.reload()
