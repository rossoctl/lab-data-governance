"""Labels carried between hops: what reached a leg through label lineage, as OPA's input.

Moved to :mod:`sentry.data_rules.labels` (s-and-p-team/sentry#13). This module only re-
exports it, so the old import path keeps working; patch the names on
:mod:`sentry.data_rules.labels`, not here.
"""

from sentry.data_rules.labels import (  # noqa: F401
    crossed,
    crossed_summary,
    data_item,
    forwarded,
    Inherited,
    InheritedEdge,
    summary,
    tiers,
)
