"""Encode JSON numbers without reducing them to binary floating-point."""

import json
import math
import sys
from decimal import Decimal, InvalidOperation


def decimal_number(literal: str) -> Decimal:
    try:
        return Decimal(literal)
    except InvalidOperation:
        raise ValueError("JSON number is outside the supported numeric range") from None


def _integer(literal: str) -> int | Decimal:
    # PostgreSQL renders positive exponents as integers. Keep ordinary
    # integers unchanged and avoid Python's int conversion limit for long ones.
    if len(literal.lstrip("-")) <= sys.int_info.default_max_str_digits:
        try:
            return int(literal)
        except ValueError:
            pass
    return decimal_number(literal)


def loads(value: str | bytes):
    return json.loads(value, parse_float=decimal_number, parse_int=_integer)


def _decimal_literal(value: Decimal, *, canonical: bool) -> str:
    if canonical:
        # Keep the existing spelling when it expresses the exact value.
        conventional = float(value)
        if math.isfinite(conventional) and Decimal(repr(conventional)) == value:
            return repr(conventional)
    sign, digits, exponent = value.as_tuple()
    end = len(digits)
    while end > 1 and digits[end - 1] == 0:
        end -= 1
        exponent += 1
    normalized = Decimal((sign, digits[:end], exponent))
    return str(normalized if canonical or len(digits) > sys.int_info.default_max_str_digits else value)


def dumps(value, *, sort_keys: bool = False, compact: bool = True, ensure_ascii: bool = True, default=None) -> str:
    """Produce JSON, preserving Decimal values as JSON numbers."""
    separators = (",", ":") if compact else (", ", ": ")
    options = dict(ensure_ascii=ensure_ascii, allow_nan=False, sort_keys=sort_keys, separators=separators)
    try:
        return json.dumps(value, **options)
    except TypeError:
        pass

    def encode(part):
        if isinstance(part, Decimal):
            if not part.is_finite():
                raise ValueError("Non-JSON numeric constant")
            return _decimal_literal(part, canonical=sort_keys)
        if isinstance(part, (list, tuple)):
            return "[" + separators[0].join(map(encode, part)) + "]"
        if isinstance(part, dict):
            items = sorted(part.items()) if sort_keys else part.items()
            return "{" + separators[0].join(
                json.dumps(key, ensure_ascii=ensure_ascii) + separators[1] + encode(item) for key, item in items
            ) + "}"
        return json.dumps(part, default=default, **options)

    return encode(value)


def canonical_bytes(value) -> bytes:
    return dumps(value, sort_keys=True, compact=False).encode("ascii")
