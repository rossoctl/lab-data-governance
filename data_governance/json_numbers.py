"""Encode JSON numbers without reducing them to binary floating-point."""

import json
import math
from decimal import Decimal, InvalidOperation


def decimal_number(literal: str) -> Decimal:
    try:
        return Decimal(literal)
    except InvalidOperation:
        raise ValueError("JSON number is outside the supported numeric range") from None


def loads(value: str | bytes):
    return json.loads(value, parse_float=decimal_number)


def _canonical_decimal(value: Decimal) -> str:
    # Preserve the existing canonical encoding for numbers whose short
    # float representation expresses the same decimal value.
    conventional = float(value)
    if math.isfinite(conventional) and Decimal(repr(conventional)) == value:
        return repr(conventional)
    sign, digits, exponent = value.as_tuple()
    end = len(digits)
    while end > 1 and digits[end - 1] == 0:
        end -= 1
        exponent += 1
    return str(Decimal((sign, digits[:end], exponent)))


def dumps(value, *, sort_keys: bool = False, compact: bool = True) -> str:
    """Produce ASCII JSON, preserving Decimal values as JSON numbers."""
    separators = (",", ":") if compact else (", ", ": ")
    options = dict(ensure_ascii=True, allow_nan=False, sort_keys=sort_keys, separators=separators)
    try:
        return json.dumps(value, **options)
    except TypeError:
        pass

    def encode(part):
        if isinstance(part, Decimal):
            if not part.is_finite():
                raise ValueError("Non-JSON numeric constant")
            return _canonical_decimal(part) if sort_keys else str(part)
        if isinstance(part, (list, tuple)):
            return "[" + separators[0].join(map(encode, part)) + "]"
        if isinstance(part, dict):
            items = sorted(part.items()) if sort_keys else part.items()
            return "{" + separators[0].join(
                json.dumps(key, ensure_ascii=True) + separators[1] + encode(item) for key, item in items
            ) + "}"
        return json.dumps(part, **options)

    return encode(value)


def canonical_bytes(value) -> bytes:
    return dumps(value, sort_keys=True, compact=False).encode("ascii")
