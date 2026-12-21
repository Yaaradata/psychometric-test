"""KB read service: approved rows only, as an immutable per-snapshot object (YAA-60, ADR-0008).

Student paths (builder, conversation, report, quiz, matching) get the KB only from here.
This package must never import the admin pool (architecture section 6).
"""

from app.kb.read.service import KbReadService, SnapshotNotFound
from app.kb.read.snapshot import KB_TABLES, KbSnapshot, Row
from app.kb.read.source import KbSource, PgKbSource

__all__ = [
    "KB_TABLES",
    "KbReadService",
    "KbSnapshot",
    "KbSource",
    "PgKbSource",
    "Row",
    "SnapshotNotFound",
]
