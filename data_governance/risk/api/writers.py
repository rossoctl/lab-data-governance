"""Who may write policies and destinations: a bearer token per writer (#419's review, S1).

With written policies on (``RISK_WRITTEN_POLICIES=on``) the API mounts routes that
replace the organisation's policy, an agent's, and a source's destination entries
(:mod:`.written_routes`). Each writer (Sentry's onboarder, an operator's tool) has its
own token, as the verdict service's gates have theirs (``VERDICT_SECRET``): Secret
``dg-writer-tokens``, one key per writer, the key the writer's name and the value its
token, mounted into the API pod as a directory, ``RISK_WRITER_TOKENS_DIR``
(``/var/run/secrets/dg-writers``), one file per key. The directory is read at each
write, so a writer added to the Secret, or a token rotated, takes effect once the
kubelet has updated the mount, with no restart.

- **Who writes is the token's**, never the request's: ``Authorization: Bearer <token>``
  names the writer (constant-time compare against every token); a body's ``writer``
  that names anyone else is refused.
- **No token, or an unknown one:** 401. **No token configured at all:** every write is
  refused (403) and the API says why in its log: written policies on with no writer is
  a deployment that cannot be written, never one anybody may write.
- A file whose name is not a writer's name (sentry's source names: letters, digits,
  ``.``, ``_``, ``-``; never ``operator``, the catalogue file's), or that holds no token,
  is skipped, and logged by name only.

Reads (``GET``) are unchanged: they need no token.
"""

from __future__ import annotations

import hmac
import logging
import os
from pathlib import Path

from sentry.data_rules.destinations import OPERATOR, EntryRefused, check_source

__all__ = ["DEFAULT_TOKENS_DIR", "tokens_dir", "tokens", "writer_of"]

log = logging.getLogger(__name__)

DEFAULT_TOKENS_DIR = "/var/run/secrets/dg-writers"


def tokens_dir() -> Path:
    """``RISK_WRITER_TOKENS_DIR``, read at each call."""
    return Path(os.environ.get("RISK_WRITER_TOKENS_DIR", "").strip() or DEFAULT_TOKENS_DIR)


def _writer_name(name: str) -> bool:
    if name == OPERATOR:
        return False
    try:
        check_source(name)
    except EntryRefused:
        return False
    return True


def tokens(directory: Path | None = None) -> dict[str, str]:
    """Every writer's token, by writer: the files of *directory* (``RISK_WRITER_TOKENS_DIR``).
    A Secret volume's own entries (``..data``, ``..2026_...``) start with a dot and are not
    writers. ``{}`` when the directory is absent or unreadable."""
    directory = tokens_dir() if directory is None else directory
    try:
        names = sorted(entry.name for entry in os.scandir(directory) if not entry.name.startswith("."))
    except OSError:
        return {}
    found: dict[str, str] = {}
    for name in names:
        if not _writer_name(name):
            log.warning("writer tokens: %r is not a writer's name; skipped", name[:64])
            continue
        try:
            token = (directory / name).read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as exc:
            log.warning("writer tokens: %s could not be read (%s); skipped", name, type(exc).__name__)
            continue
        if token:
            found[name] = token
        else:
            log.warning("writer tokens: %s holds no token; skipped", name)
    return found


def writer_of(header: str | None, known: dict[str, str]) -> str | None:
    """The writer whose token ``Authorization: Bearer <token>`` carries, else ``None``.
    Every token is compared, in constant time, whatever matched first."""
    if not header or not header.startswith("Bearer "):
        return None
    given = header[len("Bearer "):].strip().encode()
    if not given:
        return None
    writer = None
    for name, token in known.items():
        if hmac.compare_digest(given, token.encode()):
            writer = name
    return writer
