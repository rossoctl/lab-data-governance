"""The Text projection rule: a payload's JSON ``content`` to its **Classifiable text**.

Moved to :mod:`sentry.classification.projection` (s-and-p-team/sentry#13). This module
only re-exports it, so the old import path keeps working; patch the names on
:mod:`sentry.classification.projection`, not here.
"""

from sentry.classification.projection import (  # noqa: F401
    is_projectable,
    project,
)
