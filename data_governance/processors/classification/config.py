"""The classifier's config and entity table, loaded as package data.

Moved to :mod:`sentry.classification.config` (s-and-p-team/sentry#13). This module only
re-exports it, so the old import path keeps working; patch the names on
:mod:`sentry.classification.config`, not here.
"""

from sentry.classification.config import (  # noqa: F401
    load_config,
    load_entity_metadata,
)
