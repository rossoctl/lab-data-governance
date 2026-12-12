"""Compile a rule catalogue into the Rego bundle OPA serves.

Moved to :mod:`sentry.data_rules.compile` (s-and-p-team/sentry#13). This module only re-
exports it, so the old import path keeps working; patch the names on
:mod:`sentry.data_rules.compile`, not here.
"""

from sentry.data_rules.compile import (  # noqa: F401
    compile_bundle,
    reload,
)
