"""The policy-text checker: a split's rules against a scenario's expected rules and probes.

Moved to :mod:`sentry.data_rules.policy_text` (s-and-p-team/sentry#13). This module
re-exports it, so the old import path keeps working; patch the names on
:mod:`sentry.data_rules.policy_text`, not here.

The documented command still runs here (docs/policy-text-rules.md section 5), as sentry's
checker's (:func:`sentry.data_rules.policy_text.main`)::

    python -m data_governance.risk.rules.policy_text <fixture.json> <outputs.json>

It prints a line per scenario and exits 0 only when every scenario passed: 1 when any
failed or the fixture holds none, 2 for a usage error or an input it cannot read.
"""

import sys

from sentry.data_rules.policy_text import (  # noqa: F401
    caller_verdict,
    check_all,
    check_elsewhere,
    check_output,
    check_rules,
    check_unclear,
    load_fixture,
    main,
    MatchResult,
    merge,
    normal_form,
    SOFT_OUTCOMES,
)

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
