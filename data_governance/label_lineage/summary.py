"""What a leg inherited: the summary of label lineage at one leg.

Moved to :mod:`sentry.label_lineage.summary` (s-and-p-team/sentry#13). This module only
re-exports it, so the old import path keeps working; patch the names on
:mod:`sentry.label_lineage.summary`, not here.
"""

from sentry.label_lineage.summary import (  # noqa: F401
    Derivation,
    Edge,
    highest,
    LegSummary,
    LEVELS,
    status_of,
    summarize,
    TraceStatus,
)
