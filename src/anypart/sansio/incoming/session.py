from collections import deque
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any, Final, Generic, Protocol, TypeVar, cast

from anypart.errors import AnypartError

InfoT = TypeVar("InfoT")
EventT = TypeVar("EventT")
PartT = TypeVar("PartT", bound="Part[Any, Any]")
ResultT = TypeVar("ResultT")
InfoOut_co = TypeVar("InfoOut_co", covariant=True)
EventIn_contra = TypeVar("EventIn_contra", contravariant=True)


class Parser(Protocol[EventT]):
    """Incremental parser that turns incoming body chunks into format-specific events."""

    @property
    def complete(self) -> bool: ...

    @property
    def failed(self) -> bool: ...

    def feed(self, chunk: bytes) -> list[EventT]:
        """Parse a body chunk and return the events it completes."""
        ...

    def finish(self) -> None: ...

    def abort(self, error: Exception) -> None: ...


class Events(Protocol[InfoOut_co, EventIn_contra]):
    """Identify part starts, body data and part ends in parser events."""

    def part_info(self, event: EventIn_contra) -> tuple[bool, InfoOut_co | None]: ...

    def part_data(self, event: EventIn_contra) -> tuple[bool, bytes | None]: ...


class Step(Enum):
    NEED_DATA = auto()


class _ReadMode(Enum):
    BYTES = auto()
    NESTED = auto()


NEED_DATA: Final = Step.NEED_DATA


@dataclass(slots=True)
class Lifetime:
    ended: bool = False

    def check_open(self) -> None:
        if self.ended:
            raise RuntimeError("the block of this body has ended")


class Part(Generic[InfoT, EventT]):
    """One parsed part, valid until the next part is requested."""

    __slots__ = ("_ended", "_gone", "_nested", "_read_mode", "info", "session")

    def __init__(self, session: "Session[Any, Any, Any]", info: InfoT) -> None:
        self.info = info
        self.session = session
        self._ended = False
        self._gone = False
        self._nested: Session[Any, Any, Any] | None = None
        self._read_mode: _ReadMode | None = None

    def check_present(self) -> None:
        if self._gone:
            raise RuntimeError("this part is gone: read it before asking for the next part")

    def check_current(self) -> None:
        self.check_present()
        self.session.check_open()

    def claim_bytes(self) -> None:
        self._claim_body(_ReadMode.BYTES)

    def claim_nested(self) -> None:
        self._claim_body(_ReadMode.NESTED)

    def _claim_body(self, mode: _ReadMode) -> None:
        self.check_current()
        if self._read_mode is not None:
            raise RuntimeError("the part body has already been opened")
        self._read_mode = mode

    def attach_nested(self, nested: "Session[Any, Any, Any]") -> None:
        self._nested = nested

    def next_chunk(self) -> bytes | Step | None:
        if self._read_mode is not _ReadMode.BYTES:
            self.claim_bytes()
        return self.body_chunk()

    def body_chunk(self) -> bytes | Step | None:
        """Supply bytes to the chosen reader or to the internal discard path."""
        self.check_current()
        if self._ended:
            return None
        event = self.session.next_event()
        if event is NEED_DATA:
            return NEED_DATA
        if event is None:
            self._ended = True
            return None
        is_data, data = self.session.events.part_data(event)
        if is_data:
            return data
        self._ended = True
        return None

    def skip(self) -> Step | None:
        if self._gone:
            return None
        if self._nested is not None and not self._nested.drained and not self._nested.failed:
            raise RuntimeError("finish reading the nested body before leaving this part")
        while (chunk := self.body_chunk()) is not None:
            if chunk is NEED_DATA:
                return NEED_DATA
        self.retire()
        return None

    def retire(self) -> None:
        self._gone = True
        nested, self._nested = self._nested, None
        if nested is not None:
            nested.release()


class Session(Generic[InfoT, EventT, PartT]):
    """Drive an incremental parser and expose its parts without doing IO.

    The caller supplies chunks through ``receive()``. ``next_part()`` returns ``NEED_DATA`` when
    the parser needs another chunk.
    """

    __slots__ = (
        "_claimed",
        "_current",
        "_drained",
        "_events",
        "_events_api",
        "_finished",
        "_lifetime",
        "_parent_part",
        "_parser",
        "_part_type",
    )

    def __init__(
        self,
        parser: Parser[EventT],
        events: Events[InfoT, EventT],
        parent_part: "Part[Any, Any] | None" = None,
        part_type: type[Part[Any, Any]] = Part,
    ) -> None:
        self._parser: Parser[EventT] | None = parser
        self._events_api = events
        self._parent_part = parent_part
        self._lifetime = Lifetime() if parent_part is None else parent_part.session.shared_lifetime
        self._events: deque[EventT] = deque()
        self._part_type = cast("type[PartT]", part_type)
        self._current: PartT | None = None
        self._claimed = False
        self._drained = False
        self._finished = False

    def claim(self) -> None:
        if self._claimed:
            raise RuntimeError("the body is read once, inside the block: iterate or load() it")
        self._claimed = True

    @property
    def events(self) -> Events[InfoT, EventT]:
        return self._events_api

    @property
    def shared_lifetime(self) -> Lifetime:
        return self._lifetime

    @property
    def failed(self) -> bool:
        return self._parser is not None and self._parser.failed

    @property
    def drained(self) -> bool:
        return self._drained

    @property
    def parser(self) -> Parser[EventT]:
        if self._parser is None:
            raise RuntimeError("this body has ended")
        return self._parser

    def check_open(self) -> None:
        self._lifetime.check_open()
        parent = self._parent_part
        while parent is not None:
            parent.check_present()
            parent = parent.session._parent_part  # noqa: SLF001  # walk the enclosing sessions

    def receive(self, chunk: bytes | None) -> None:
        """Feed a body chunk to the parser, or pass ``None`` to mark end of input."""
        self.check_open()
        if self._finished:
            if chunk is None:
                return
            raise RuntimeError("the stream has already ended")
        if chunk is None:
            self._finish()
            return
        try:
            self._events.extend(self.parser.feed(chunk))
        except AnypartError as error:
            self._failed(error)
            raise

    def stream_failed(self, error: Exception) -> None:
        self.parser.abort(error)
        self._failed(error)

    def next_event(self) -> EventT | Step | None:
        self.check_open()
        if self._events:
            return self._events.popleft()
        if self.parser.complete:
            self._finish()
            return None
        return None if self._finished else NEED_DATA

    def next_part(self) -> PartT | Step | None:
        """Drain the current part, then return the next part, NEED_DATA, or None at end."""
        self.check_open()
        if self._current is not None:
            if self._current.skip() is NEED_DATA:
                return NEED_DATA
            self._current = None
        while True:
            event = self.next_event()
            if event is None:
                self._drained = True
            if event is NEED_DATA or event is None:
                return event
            is_start, info = self._events_api.part_info(event)
            if is_start:
                if info is None:
                    raise RuntimeError("part-start event has no part metadata")
                self._current = self._part_type(self, info)
                return self._current

    def drain(self) -> Step | None:
        if self.failed:
            return None
        while (part := self.next_part()) is not None:
            if part is NEED_DATA:
                return NEED_DATA
        return None

    def end(self) -> None:
        self._claimed = True
        self._lifetime.ended = True
        self.release()

    def release(self) -> None:
        self._parser = None
        self._events.clear()
        if self._current is not None:
            self._current.retire()
            self._current = None

    def _finish(self) -> None:
        if self._finished:
            return
        try:
            self.parser.finish()
        except AnypartError as error:
            self._failed(error)
            raise
        self._finished = True

    def _failed(self, error: Exception) -> None:
        self._events.clear()
        if self._parent_part is not None and isinstance(error, AnypartError):
            self._parent_part.session.stream_failed(error)
