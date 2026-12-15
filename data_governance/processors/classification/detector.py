"""The detector seam: the narrow text-in / annotations-out boundary.

Moved to :mod:`sentry.classification.detector` (s-and-p-team/sentry#13). This module
only re-exports it (and ``DEFAULT_MODEL_DIR``, now in :mod:`sentry.classification.model`),
so the old import path keeps working; patch the names on sentry's modules, not here.
"""

from sentry.classification.detector import (  # noqa: F401
    Annotation,
    Detector,
    ModelDetector,
    NullDetector,
)
from sentry.classification.model import DEFAULT_MODEL_DIR  # noqa: F401
