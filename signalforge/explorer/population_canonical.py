"""Experimental canonical-byte proof for SF367; not scientific admission authority.

Decimal tokens remain opaque, including during canonical identity reconstruction.
No whole-document JSON/Decimal decoder is used. Callers own independently pinned
byte limits, custody and qualification; successful parsing proves none of those.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from signalforge.explorer.contracts import AdapterUnavailable

_INTEGER = re.compile(rb"(?:0|-?[1-9][0-9]*)\Z")
_DECIMAL = re.compile(rb"-?(?:0|[1-9][0-9]*)(?:\.[0-9]*[1-9])?\Z")
_STRING = re.compile(
    rb'"(?:[^\x00-\x1f"\\]|\\(?:["\\bfnrt]|u00(?:0[0-7bef]|1[0-9a-f])))*"\Z'
)
_ECONOMIC = frozenset({
    "entry_price", "exit_price", "modeled_stop_price", "modeled_target_price", "r",
    "from_level", "to_level", "modeled_base",
})



@dataclass(frozen=True, repr=False)
class OpaqueNumber:
    """Canonical numeric token; representation deliberately omits its contents."""

    kind: str
    token: bytes

    def __repr__(self) -> str:
        return "OpaqueNumber()"


@dataclass(frozen=True, repr=False)
class OpaqueText:
    """Economic string retained as canonical bytes, never parsed as a number."""

    token: bytes

    def __repr__(self) -> str:
        return "OpaqueText()"


def canonical_bytes(value: object) -> bytes:
    """Reconstruct type-tagged identity bytes without numeric evaluation."""
    def string(text: str) -> bytes:
        return json.dumps(text, ensure_ascii=False).encode("utf-8")

    if isinstance(value, OpaqueNumber):
        return b'["' + value.kind.encode() + b'",' + value.token + b']'
    if isinstance(value, OpaqueText):
        return b'["str",' + value.token + b']'
    if value is None:
        return b'["null"]'
    if type(value) is bool:
        return b'["bool",' + (b'true' if value else b'false') + b']'
    if type(value) is int:
        return b'["int",' + string(str(value)) + b']'
    if isinstance(value, str):
        return b'["str",' + string(value) + b']'
    if isinstance(value, list):
        return b'["list",[' + b','.join(canonical_bytes(v) for v in value) + b']]'
    if isinstance(value, dict) and all(isinstance(k, str) for k in value):
        return b'["map",[' + b','.join(
            b'[' + string(k) + b',' + canonical_bytes(value[k]) + b']'
            for k in sorted(value)
        ) + b']]'
    raise AdapterUnavailable()


def identity(value: dict[str, object]) -> str:
    """Match configuration identity while keeping economic tokens opaque."""
    return sha256(canonical_bytes(value)).hexdigest()


def decode(raw: bytes, *, maximum_bytes: int, check: Callable[[], None]) -> dict[str, Any]:
    """Validate exact canonical grammar within the independently supplied byte budget.

    Numeric grammar checks are lexical. Decimal canonicality follows the legacy
    verifier's precision-28 normalisation, without constructing a Decimal. A
    malformed excluded number denies source integrity; its economic correctness
    is never assessed. Excessive nesting/allocation fails closed, not partially.
    """
    try:
        if (type(raw) is not bytes or type(maximum_bytes) is not int
                or not 0 < len(raw) <= maximum_bytes):
            raise AdapterUnavailable()
        offset = 0

        def take(token: bytes) -> None:
            nonlocal offset
            if not raw.startswith(token, offset):
                raise AdapterUnavailable()
            offset += len(token)

        def string_token() -> bytes:
            nonlocal offset
            start = offset
            take(b'"')
            while offset < len(raw):
                byte = raw[offset]
                offset += 1
                if byte == 92:
                    offset += 1
                elif byte == 34:
                    token = raw[start:offset]
                    # Validate UTF-8 and canonical escapes without JSON-decoding
                    # an economic string or constructing any numeric value.
                    token.decode("utf-8", errors="strict")
                    if _STRING.fullmatch(token) is None:
                        raise AdapterUnavailable()
                    return token
            raise AdapterUnavailable()

        def text() -> str:
            token = string_token()
            value = json.loads(token)
            if (type(value) is not str or
                    json.dumps(value, ensure_ascii=False).encode() != token):
                raise AdapterUnavailable()
            return value

        def node(*, economic: bool = False) -> Any:
            check()
            take(b'[')
            kind = text()
            if kind == "null":
                take(b']')
                return None
            take(b',')
            if kind == "str":
                answer: Any = OpaqueText(string_token()) if economic else text()
            elif kind == "bool":
                answer = raw.startswith(b'true', offset)
                take(b'true' if answer else b'false')
            elif kind in ("int", "decimal"):
                token = string_token()
                payload = token[1:-1]
                if kind == "int":
                    valid = _INTEGER.fullmatch(payload) is not None
                else:
                    digits = payload.lstrip(b'-').replace(b'.', b'').strip(b'0')
                    valid = (_DECIMAL.fullmatch(payload) is not None
                             and payload != b'-0' and len(digits) <= 28)
                if not valid:
                    raise AdapterUnavailable()
                # Field meaning is established by the validator, never the parser.
                answer = OpaqueNumber(kind, token)
            elif kind in ("map", "list"):
                take(b'[')
                answer = {} if kind == "map" else []
                previous: str | None = None
                while not raw.startswith(b']', offset):
                    if previous is not None or (kind == "list" and answer):
                        take(b',')
                    if kind == "map":
                        take(b'[')
                        key = text()
                        if previous is not None and key <= previous:
                            raise AdapterUnavailable()
                        previous = key
                        take(b',')
                        answer[key] = node(economic=economic or key in _ECONOMIC)
                        take(b']')
                    else:
                        answer.append(node(economic=economic))
                take(b']')
            else:
                raise AdapterUnavailable()
            take(b']')
            return answer

        result = node()
        take(b'\n')
        if offset != len(raw) or not isinstance(result, dict):
            raise AdapterUnavailable()
        if canonical_bytes(result) + b'\n' != raw:
            raise AdapterUnavailable()
        check()
        return result
    except (ValueError, TypeError, ArithmeticError, RecursionError, MemoryError):
        raise AdapterUnavailable() from None
