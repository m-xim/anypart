from collections.abc import AsyncIterable, Iterable
from dataclasses import dataclass
from os import PathLike
from typing import Protocol, cast, runtime_checkable

from anypart.errors import BodyChangedError


@dataclass(frozen=True, slots=True)
class Bytes:
    data: bytes | bytearray | memoryview
    """Stored as bytes. A `bytearray` or `memoryview` is copied at construction."""

    def __post_init__(self) -> None:
        if isinstance(self.data, bytearray | memoryview):
            object.__setattr__(self, "data", bytes(self.data))
        elif not isinstance(self.data, bytes):
            raise TypeError(f"Bytes takes bytes, not {type(self.data).__name__}")

    def segment(self) -> "Segment":
        return cast("bytes", self.data)


@dataclass(frozen=True, slots=True)
class Text:
    """Text encoded with the part's charset, or the message's charset if omitted.

    The encoder raises `EncodeError` if the text cannot be encoded.
    """

    value: str


@dataclass(frozen=True, slots=True)
class File:
    path: str | PathLike[str]

    def segment(self) -> "Segment":
        return self


@dataclass(frozen=True, slots=True)
class FileSlice:
    """Send `length` bytes starting at byte `offset` in the file."""

    path: str | PathLike[str]
    offset: int
    length: int

    def __post_init__(self) -> None:
        if self.offset < 0 or self.length < 0:
            raise ValueError("FileSlice offset and length must not be negative")

    def segment(self) -> "Segment":
        return self


@dataclass(frozen=True, slots=True)
class Stream:
    chunks: Iterable[bytes] | AsyncIterable[bytes]
    size: int | None = None
    """Expected byte count before transfer encoding, or `None` if unknown."""

    def __post_init__(self) -> None:
        if self.size is not None:
            if not isinstance(self.size, int) or isinstance(self.size, bool):
                raise TypeError("Stream size must be an integer or None")
            if self.size < 0:
                raise ValueError("Stream size must not be negative")

        if isinstance(self.chunks, bytes | bytearray | memoryview | str):
            raise TypeError(f"Stream takes chunks: for a {type(self.chunks).__name__} use Bytes")

    def segment(self) -> "Segment":
        return self

    def check(self, sent: int, *, done: bool = False) -> None:
        if self.size is None:
            return
        if sent > self.size:
            raise BodyChangedError("a Stream is longer than its declared size")
        if done and sent != self.size:
            raise BodyChangedError("a Stream is shorter than its declared size")


Segment = bytes | File | FileSlice | Stream


@runtime_checkable
class Leaf(Protocol):
    """A body that supplies one segment."""

    __slots__ = ()

    def segment(self) -> Segment: ...
