from anypart.sansio.mime.body.session import (
    NEED_DATA,
    Events,
    Lifetime,
    Parser,
    Part,
    Session,
    Step,
)

# A small read batch amortizes parser entry overhead when consuming the whole stream
COALESCE_SIZE = 4 << 10

__all__ = [
    "COALESCE_SIZE",
    "NEED_DATA",
    "Events",
    "Lifetime",
    "Parser",
    "Part",
    "Session",
    "Step",
]
