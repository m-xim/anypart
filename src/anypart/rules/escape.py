import re
from dataclasses import dataclass, field

from anypart.errors import EncodeError

_HEADER_BREAKING = frozenset('\r\n"')
_QUOTE_AND_BACKSLASH = frozenset('"\\')
_HEX = re.compile("%([0-9A-Fa-f]{2})")
_PAIR_OR_HEX = re.compile(r"\\(.)|%([0-9A-Fa-f]{2})")


@dataclass(frozen=True, slots=True)
class Escape:
    """Escaping rules for quoted Content-Disposition parameters.

    `chars` contains the ASCII characters to escape and must include CR, LF and double quote.
    `quoted_pairs` uses RFC 9110 syntax for double quotes and backslashes.
    """

    chars: frozenset[str]
    strict: bool = False
    quoted_pairs: bool = False

    _encoding: dict[int, str] | None = field(init=False, repr=False, compare=False)
    _decoding: dict[str, str] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not self.chars >= _HEADER_BREAKING:
            raise ValueError('Escape.chars must include CR, LF and "')
        if not all(len(c) == 1 and c.isascii() for c in self.chars):
            raise ValueError(f"Escape.chars takes single ASCII characters only, got {self.chars!r}")

        hexed = self.chars - _QUOTE_AND_BACKSLASH if self.quoted_pairs else self.chars
        encoding = None
        if self.chars != _HEADER_BREAKING:
            encoding = {ord(c): f"%{ord(c):02X}" for c in hexed}
            if self.quoted_pairs:
                encoding |= {ord('"'): '\\"', ord("\\"): "\\\\"}
        object.__setattr__(self, "_encoding", encoding)
        object.__setattr__(self, "_decoding", {f"{ord(c):02X}": c for c in hexed})

    @property
    def reversible(self) -> bool:
        """True if `decode(encode_name(x)) == x` for every name that `encode_name` accepts."""
        return "%" in self.chars or self.strict

    def encode_name(self, value: str) -> str:
        """Escape a field name. In strict mode, reject names that would decode differently."""
        # A literal %XX survives only if all three characters are left unchanged
        if (
            self.strict
            and "%" not in self.chars
            and "%" in value
            and any(
                match[1].upper() in self._decoding and self.chars.isdisjoint(match[1])
                for match in _HEX.finditer(value)
            )
        ):
            raise EncodeError(f"name {value!r} contains a %XX sequence the receiver would decode")
        return self._encode(value)

    def encode_filename(self, value: str) -> str:
        """Escape a filename, allowing ambiguous sequences such as `%22` in WHATWG mode."""
        return self._encode(value)

    def _encode(self, value: str) -> str:
        if self._encoding is not None:
            return value.translate(self._encoding)
        if self.quoted_pairs:
            # Reversing these replacements would double the backslashes added for quotes
            value = value.replace("\\", "\\\\").replace('"', '\\"')
        else:
            value = value.replace('"', "%22")
        return value.replace("\r", "%0D").replace("\n", "%0A")

    def decode(self, value: str) -> str:
        if "%" not in value and (not self.quoted_pairs or "\\" not in value):
            return value

        decoding = self._decoding
        if not self.quoted_pairs:
            return _HEX.sub(lambda m: decoding.get(m[1].upper()) or m[0], value)
        # Decode in one pass so a percent sign from a quoted pair stays literal
        return _PAIR_OR_HEX.sub(lambda m: m[1] or decoding.get(m[2].upper()) or m[0], value)


def percent(chars: str = "", *, strict: bool = False, quoted_pairs: bool = False) -> Escape:
    """Create an escape policy for `chars` plus CR, LF and double quote.

    Include `%` to preserve literal percent escapes in both names and filenames.
    """
    return Escape(frozenset(chars) | _HEADER_BREAKING, strict=strict, quoted_pairs=quoted_pairs)


WHATWG = percent(strict=True)
"""HTML multipart escapes with lone line breaks preserved for round trips."""

RFC9110 = percent(strict=True, quoted_pairs=True)
"""RFC 9110 quoted pairs with percent-encoding for CR and LF.

Parse with `ContentDisposition.parse(..., quoted_pairs=True)` before calling `decode`.
"""

__all__ = ["RFC9110", "WHATWG", "Escape", "percent"]
