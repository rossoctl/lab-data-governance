"""Operator configuration for Cortex Source namespaces."""

import json
import os
import re

CORTEX_SOURCE_TYPE = "cortex"
DEFAULT_SOURCE_ID = "cortex"
_SETTING = "DG_CORTEX_SOURCE_NAMES"
_SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def valid_source_id(source_id: str) -> bool:
    # /api/sources/events is the catalogue's live stream.
    return bool(_SLUG.fullmatch(source_id)) and source_id != "events"


def configured_source_names() -> dict[str, str]:
    error = f"{_SETTING} must be a JSON object mapping Source IDs to nonempty display names"
    try:
        names = json.loads(os.environ.get(_SETTING, "{}"))
    except ValueError:
        raise ValueError(error) from None
    if not isinstance(names, dict) or any(
        not valid_source_id(source_id) or not isinstance(name, str) or not name.strip()
        for source_id, name in names.items()
    ):
        raise ValueError(error)
    return {DEFAULT_SOURCE_ID: "Cortex"} | {
        source_id: name.strip() for source_id, name in names.items()
    }
