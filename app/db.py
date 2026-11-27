"""SQLite storage layer for URLShot.

The whole service persists to a single SQLite database file so it can run
anywhere with zero infrastructure. Design decisions:

- Connections are opened per call (cheap with SQLite) and always closed in
  ``finally`` blocks, so no connection state leaks between requests.
- All write operations are serialised with a module-level ``threading.Lock``
  to keep concurrent FastAPI threadpool workers from interleaving
  read-modify-write sequences.
- Timestamps are stored as ISO-8601 UTC strings; strings in this format
  compare chronologically as plain text.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

DB_PATH = os.environ.get(
    "URLSHOT_DB",
    str(Path(__file__).resolve().parent / "urlshot.db"),
)

#: Serialises every write so concurrent request threads cannot interleave.
_write_lock = threading.Lock()

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS links (
    code       TEXT PRIMARY KEY,
    url        TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NULL,
    clicks     INTEGER NOT NULL DEFAULT 0
)
"""


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _parse_utc(value: str) -> Optional[datetime]:
    """Parse an ISO-8601 string; naive values are assumed to be UTC."""
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def init_db() -> None:
    """Create the links table if it does not exist yet."""
    with _write_lock:
        conn = _connect()
        try:
            conn.execute(_CREATE_TABLE)
            conn.commit()
        finally:
            conn.close()


def create_link(
    code: str,
    url: str,
    created_at: str,
    expires_at: Optional[str] = None,
) -> None:
    """Insert a new link row.

    Raises:
        ValueError: ``"code-taken"`` when the code already exists.
    """
    with _write_lock:
        conn = _connect()
        try:
            try:
                conn.execute(
                    "INSERT INTO links (code, url, created_at, expires_at, clicks)"
                    " VALUES (?, ?, ?, ?, 0)",
                    (code, url, created_at, expires_at),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                raise ValueError("code-taken") from None
        finally:
            conn.close()


def get_link(code: str) -> Optional[dict]:
    """Return the link row as a dict, or None when the code is unknown."""
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT code, url, created_at, expires_at, clicks FROM links"
            " WHERE code = ?",
            (code,),
        ).fetchone()
    finally:
        conn.close()
    return dict(row) if row is not None else None


def increment_clicks(code: str) -> None:
    """Atomically bump the click counter for a code (no-op if unknown)."""
    with _write_lock:
        conn = _connect()
        try:
            conn.execute(
                "UPDATE links SET clicks = clicks + 1 WHERE code = ?", (code,)
            )
            conn.commit()
        finally:
            conn.close()


def purge_expired(now: Optional[datetime] = None) -> int:
    """Delete every row whose ``expires_at`` is in the past; return the count."""
    if now is None:
        now = datetime.now(timezone.utc)
    with _write_lock:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT code, expires_at FROM links WHERE expires_at IS NOT NULL"
            ).fetchall()
            expired = [
                row["code"]
                for row in rows
                if (expiry := _parse_utc(row["expires_at"])) is not None
                and expiry < now
            ]
            if not expired:
                return 0
            placeholders = ", ".join("?" for _ in expired)
            cursor = conn.execute(
                f"DELETE FROM links WHERE code IN ({placeholders})", expired
            )
            conn.commit()
            return cursor.rowcount
        finally:
            conn.close()
