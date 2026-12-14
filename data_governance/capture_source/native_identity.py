"""Source-qualified keys compatible with native context and entity IDs."""

import hashlib
import json
from dataclasses import dataclass
from uuid import UUID, uuid5

from data_governance import db

_NAMESPACE = UUID("6ef76e69-5610-4d56-8101-86e6c7a09435")


def natural_key(*parts: str) -> str:
    # Route and model labels may exceed PostgreSQL's unique-index tuple limit.
    # Keep the full typed labels in evidence and index their versioned key.
    encoded = json.dumps(parts, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return "capture-v1:" + hashlib.sha256(encoded).hexdigest()


def native_id(*parts: str) -> str:
    return uuid5(_NAMESPACE, natural_key(*parts)).hex


@dataclass(frozen=True)
class ExchangeIdentity:
    source_id: str
    instance_id: str
    exchange_id: str

    def parts(self) -> tuple[str, str, str]:
        return self.source_id, self.instance_id, self.exchange_id

    @property
    def interaction_id(self) -> str:
        return native_id("llm-interaction", *self.parts())


def lock_exchange(tx: db.Transaction, identity: ExchangeIdentity) -> None:
    """Serialize first admission with the publication's check for an absent phase."""
    tx.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
        (natural_key("exchange", *identity.parts()),),
    )
