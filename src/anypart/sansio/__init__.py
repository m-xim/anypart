"""Shared primitives for encoding and decoding without IO. MIME format implementations live in
`anypart.sansio.mime` and use the shared `incoming` and `outgoing` packages.
"""

CHUNK_SIZE = 64 << 10  # read size for files and spooled parts
