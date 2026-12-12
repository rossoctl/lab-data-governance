"""The **Classification** verdict over one payload: ``Verdict`` and ``classify``.

Moved to :mod:`sentry.classification.verdict` (s-and-p-team/sentry#13). This module only
re-exports it, so the old import path keeps working; patch the names on
:mod:`sentry.classification.verdict`, not here.
"""

from sentry.classification.verdict import (  # noqa: F401
    classify,
    STUB_MODEL_VERSION,
    Verdict,
)
