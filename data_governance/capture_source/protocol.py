"""Bounded validation of the Cortex capture envelopes."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import re
from dataclasses import dataclass
from urllib.parse import unquote_plus, urlsplit

REQUEST_BYTES = 32 << 20
RESPONSE_BYTES = 10 << 20
METADATA_BYTES = 64 << 10
CANCEL_REASON_CHARS = 1024
SOURCE_DISPLAY_NAME_CHARS = 256
IDENTIFIER = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
_CREDENTIAL_PARTS = {
    "accesstoken", "apikey", "apisecret", "auth", "authentication", "authorization",
    "authtoken", "bearer", "clientsecret", "cookie", "cookies", "credential",
    "credentials", "idtoken", "key", "password", "refreshtoken", "secret", "sessionid",
    "sig", "signature", "token",
}
_UNSAFE_HEADER_NAMES = {"referer", "location", "content-location", "link"}
MAX_DECISION_WAIT_SECONDS = 30

_DEFAULTS = {"status_code": 0, "content_type": "", "model": "", "decision_timeout_ms": 300000}
_REQUIRED = {"id", "exchange_id", "phase", "state", "method", "url", "headers"}


class CaptureError(Exception):
    def __init__(self, code: str, status: int = 422) -> None:
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class CreateEnvelope:
    metadata: dict
    body: bytes
    fingerprint: str


def _unique_fields(fields: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for name, value in fields:
        if name in result:
            raise ValueError
        result[name] = value
    return result


def _reject_constant(_value: str) -> None:
    raise ValueError


def load_envelope(body: bytes | bytearray) -> dict:
    try:
        payload = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=_unique_fields,
            parse_constant=_reject_constant,
        )
    except (ValueError, RecursionError):
        raise CaptureError("invalid_envelope") from None
    if not isinstance(payload, dict):
        raise CaptureError("invalid_envelope")
    return payload


def _usable_text(value: object) -> bool:
    # PostgreSQL JSONB and UTF-8 cannot represent NUL or unpaired surrogates.
    if not isinstance(value, str) or "\x00" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _require_text(value: object, limit: int, code: str, *, required: bool = False) -> None:
    if not _usable_text(value) or len(value) > limit or (required and not value):
        raise CaptureError(code)


def registration_display_name(payload: dict) -> str:
    if payload.keys() != {"display_name"}:
        raise CaptureError("invalid_envelope")
    value = payload["display_name"]
    _require_text(value, SOURCE_DISPLAY_NAME_CHARS, "invalid_display_name")
    name = value.strip()
    if not name:
        raise CaptureError("invalid_display_name")
    return name


def _credential_name(name: str) -> bool:
    parts = re.findall(r"[a-z0-9]+", name.lower())
    return bool(_CREDENTIAL_PARTS.intersection(parts)) or "".join(parts) in _CREDENTIAL_PARTS


def _safe_url(value: str) -> str:
    try:
        if any(ord(char) <= 32 or ord(char) == 127 for char in value):
            raise ValueError
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ValueError
        # Validate the authority before retaining it without user information.
        _ = parts.port
    except ValueError:
        raise CaptureError("invalid_url") from None
    query = ""
    if ";" not in parts.query and not re.search(r"%(?![0-9a-fA-F]{2})", parts.query):
        query = "&".join(
            item for item in parts.query.split("&")
            if not _credential_name(unquote_plus(item.partition("=")[0]))
        )
    return parts._replace(netloc=parts.netloc.rsplit("@", 1)[-1], query=query, fragment="").geturl()


def _safe_headers(headers: object) -> dict:
    if not isinstance(headers, dict):
        raise CaptureError("invalid_headers")
    safe = {}
    for name, values in headers.items():
        if not _HEADER_NAME.fullmatch(name) or not isinstance(values, list):
            raise CaptureError("invalid_headers")
        if any(not _usable_text(value) for value in values):
            raise CaptureError("invalid_headers")
        if name.lower() not in _UNSAFE_HEADER_NAMES and not _credential_name(name):
            safe[name] = values
    return safe


def base64_wire_bytes(limit: int) -> int:
    return 4 * ((limit + 2) // 3)


def decode_body(value: object, limit: int) -> bytes:
    if not isinstance(value, str):
        raise CaptureError("invalid_base64")
    if len(value) > base64_wire_bytes(limit):
        raise CaptureError("capture_limit", 413)
    try:
        body = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise CaptureError("invalid_base64") from None
    if len(body) > limit:
        raise CaptureError("capture_limit", 413)
    return body


def _json_bytes(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def validate_create(payload: dict) -> CreateEnvelope:
    metadata = {key: value for key, value in payload.items() if key != "body_base64"}
    if not _REQUIRED <= metadata.keys() or metadata.keys() - _REQUIRED - _DEFAULTS.keys():
        raise CaptureError("invalid_envelope")
    phase_id = metadata["id"]
    if not isinstance(phase_id, str) or not IDENTIFIER.fullmatch(phase_id):
        raise CaptureError("invalid_id")
    for key, limit in (("exchange_id", 128), ("method", 32), ("url", 8192)):
        _require_text(metadata[key], limit, "invalid_" + key, required=True)
    phase = metadata["phase"]
    if phase not in ("request", "response"):
        raise CaptureError("invalid_phase")
    initial_state = "pending" if phase == "request" else "capturing"
    if metadata["state"] != initial_state:
        raise CaptureError("invalid_state")

    defaults = _DEFAULTS | metadata
    for key in ("content_type", "model"):
        if not _usable_text(defaults[key]):
            raise CaptureError("invalid_" + key)
    status = defaults["status_code"]
    if type(status) is not int or not (status == 0 or 100 <= status <= 599):
        raise CaptureError("invalid_status_code")
    timeout = defaults["decision_timeout_ms"]
    if type(timeout) is not int or not 0 <= timeout <= (1 << 63) - 1:
        raise CaptureError("invalid_decision_timeout")

    safe_headers = _safe_headers(defaults["headers"])
    safe_url = _safe_url(defaults["url"])
    if len(_json_bytes(metadata)) > METADATA_BYTES:
        raise CaptureError("metadata_limit", 413)
    value = payload.get("body_base64")
    body = decode_body(
        "" if value is None else value,
        REQUEST_BYTES if phase == "request" else RESPONSE_BYTES,
    )
    fingerprint = hashlib.sha256(_json_bytes(defaults))
    fingerprint.update(b"\0")
    fingerprint.update(body)
    safe_metadata = defaults | {"headers": safe_headers, "url": safe_url}
    return CreateEnvelope(safe_metadata, body, fingerprint.hexdigest())


def cancel_fingerprint(payload: dict) -> str:
    if payload.keys() - {"reason"}:
        raise CaptureError("invalid_envelope")
    reason = payload.get("reason", "")
    _require_text(reason, CANCEL_REASON_CHARS, "invalid_cancel_reason")
    return hashlib.sha256(reason.encode()).hexdigest()
