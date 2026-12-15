"""The rule compiler: dg's rule format to the Rego OPA serves.

Moved to :mod:`sentry.data_rules.rego` (s-and-p-team/sentry#13). This module only re-
exports it, so the old import path keeps working; patch the names on
:mod:`sentry.data_rules.rego`, not here.
"""

from sentry.data_rules.rego import (  # noqa: F401
    compile_policy,
    FALLBACK_RULE_ID,
)
