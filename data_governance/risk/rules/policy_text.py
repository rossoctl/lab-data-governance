"""The policy-text checker: a split's rules against a scenario's expected rules and probes.

Moved to :mod:`sentry.data_rules.policy_text` (s-and-p-team/sentry#13). This module only
re-exports it, so the old import path keeps working; patch the names on
:mod:`sentry.data_rules.policy_text`, not here.
"""

from sentry.data_rules.policy_text import (  # noqa: F401
    caller_verdict,
    check_all,
    check_elsewhere,
    check_output,
    check_rules,
    check_unclear,
    load_fixture,
    MatchResult,
    merge,
    normal_form,
    SOFT_OUTCOMES,
)
