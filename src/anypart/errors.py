from typing import ClassVar


class AnypartError(Exception):
    """Base of all anypart errors."""

    status: ClassVar[int | None] = None
    """The HTTP code."""

    def __init__(self, *args: object, part: str | None = None) -> None:
        super().__init__(*args)
        self.part = part
        """The name of the part it is about, when it is about one (as sent: trust it as little)."""


class EncodeError(AnypartError):
    """The message being built breaks the standard."""


class DecodeError(AnypartError):
    """The message is malformed, or breaks a rule that parsers are known to disagree on (400)."""

    status = 400


class LimitError(AnypartError):
    """The message is past a bound of `Limits` (413)."""

    status = 413

    def __init__(self, *args: object, limit: str, value: int, part: str | None = None) -> None:
        super().__init__(*args, part=part)
        self.limit = limit
        """The field of `Limits` or `PartPolicy` that was passed: `"max_body"`, `"max_size"`..."""
        self.value = value


class PolicyError(AnypartError):
    """The message is well formed but not what you accept: a part the form has no place for,
    or (`LoadError`) values that don't fit the model (422)."""

    status = 422


class MediaTypeError(PolicyError):
    """A part's format is not one you accept: its Content-Type, charset or
    Content-Transfer-Encoding (415 Unsupported Media Type, RFC 9110 §15.5.16)."""

    status = 415


class BodyChangedError(AnypartError):
    """A body changed while being sent; drop the connection."""
