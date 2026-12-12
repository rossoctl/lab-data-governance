"""The in-process NER model: ``ModelDetector`` and its inference (the classifier extra).

Moved to :mod:`sentry.classification.model` (s-and-p-team/sentry#13). This module only
re-exports it, so the old import path keeps working; patch the names on
:mod:`sentry.classification.model`, not here.
"""

from sentry.classification.model import (  # noqa: F401
    BASE_TOKENIZER,
    DEFAULT_MODEL_DIR,
    default_model_dir,
    get_optimal_device,
    group_annotations,
    MAX_LENGTH,
    MODEL_DIR_ENV,
    ModelDetector,
    predict_entities,
    STRIDE,
)
