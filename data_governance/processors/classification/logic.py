"""The classification logic: **Findings** and a document-level summary from annotations.

Moved to :mod:`sentry.classification.logic` (s-and-p-team/sentry#13). This module only
re-exports it, so the old import path keeps working; patch the names on
:mod:`sentry.classification.logic`, not here.
"""

from sentry.classification.logic import (  # noqa: F401
    aggregate_document_sensitivity,
    aggregate_domains,
    aggregate_regulatory_tags,
    build_finding,
    calculate_finding_sensitivity_level,
    Classification,
    classify_text,
    detect_identity_bundles,
)
