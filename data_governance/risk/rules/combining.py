"""Combining the decisions of several rules into one.

Moved to :mod:`sentry.data_rules.combining` (s-and-p-team/sentry#13). This module only
re-exports it, so the old import path keeps working; patch the names on
:mod:`sentry.data_rules.combining`, not here.
"""

from sentry.data_rules.combining import (  # noqa: F401
    combine,
)
