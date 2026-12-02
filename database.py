"""SQLite persistence layer (aiosqlite).

Tables:
  admins             - authorized Telegram user IDs (synced from ADMIN_IDS)
  settings           - key/value settings (destination channel)
  posts              - one row per publish attempt (success/failed, timestamps, message IDs)
  error_log          - recent error details (trimmed automatically)
  processed_updates  - Telegram update IDs already handled (duplicate protection)
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Sequence

import aiosqlite

logger = logging.getLogger(__name__)

_TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
_MAX_ERROR_ROWS = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS admins (
    user_id  INTEGER PRIMARY KEY,
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS posts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    status     TEXT NOT NULL CHECK (status IN ('success', 'failed')),
    admin_id   INTEGER,
    channel_id INTEGER,
    message_id INTEGER,
    url        TEXT,
    error      TEXT
);
CREATE INDEX IF NOT EXISTS idx_posts_status_created ON posts (status, created_at);
CREATE TABLE IF NOT EXISTS error_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    context    TEXT NOT NULL,
    message    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS processed_updates (
    update_id    INTEGER PRIMARY KEY,
    processed_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime(_TS_FORMAT)


@dataclass(frozen=True, slots=True)
class Channel:
    chat_id: int
    title: str
    username: str | None


@dataclass(frozen=True, slots=True)
class Stats:
    success: int
    failed: int
    success_24h: int
    failed_24h: int
    last_success_at: str | None
    last_failure_at: str | None


class Database:
    def __init__(self, path: Path, redact: Sequence[str] = ()) -> None:
        self._path = Path(path)
        self._secrets = tuple(s for s in redact if s)
        self._conn: aiosqlite.Connection | None = None

    # ------------------------------------------------------------------ lifecycle
    async def connect(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._path)
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA synchronous=NORMAL")
        await self._conn.execute("PRAGMA busy_timeout=5000")
        await self._conn.executescript(SCHEMA)
        await self._conn.commit()
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            logger.debug("Could not restrict database file permissions.")

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected.")
        return self._conn

    def _clean(self, text: str, limit: int = 500) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text[:limit]

    # ------------------------------------------------------------------ admins
    async def sync_admins(self, user_ids: Sequence[int]) -> None:
        """Make the admins table match the configured ADMIN_IDS exactly."""
        ids = list(dict.fromkeys(int(i) for i in user_ids))
        placeholders = ",".join("?" for _ in ids)
        await self.conn.execute(f"DELETE FROM admins WHERE user_id NOT IN ({placeholders})", ids)
        await self.conn.executemany(
            "INSERT OR IGNORE INTO admins (user_id, added_at) VALUES (?, ?)",
            [(i, _now()) for i in ids],
        )
        await self.conn.commit()

    async def is_admin(self, user_id: int) -> bool:
        async with self.conn.execute("SELECT 1 FROM admins WHERE user_id = ?", (user_id,)) as cur:
            return await cur.fetchone() is not None

    async def admin_count(self) -> int:
        async with self.conn.execute("SELECT COUNT(*) FROM admins") as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else 0

    # ------------------------------------------------------------------ settings / channel
    async def _set_setting(self, key: str, value: str) -> None:
        await self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    async def _get_settings(self, *keys: str) -> dict[str, str]:
        placeholders = ",".join("?" for _ in keys)
        async with self.conn.execute(
            f"SELECT key, value FROM settings WHERE key IN ({placeholders})", keys
        ) as cur:
            return {k: v for k, v in await cur.fetchall()}

    async def set_channel(self, chat_id: int, title: str, username: str | None) -> None:
        await self._set_setting("channel_id", str(chat_id))
        await self._set_setting("channel_title", title)
        await self._set_setting("channel_username", username or "")
        await self.conn.commit()

    async def get_channel(self) -> Channel | None:
        data = await self._get_settings("channel_id", "channel_title", "channel_username")
        raw_id = data.get("channel_id")
        if not raw_id:
            return None
        try:
            chat_id = int(raw_id)
        except ValueError:
            return None
        return Channel(
            chat_id=chat_id,
            title=data.get("channel_title") or str(chat_id),
            username=data.get("channel_username") or None,
        )

    # ------------------------------------------------------------------ duplicate protection
    async def mark_update_processed(self, update_id: int) -> bool:
        """Record an update ID. Returns False if it was already processed before."""
        async with self.conn.execute(
            "INSERT OR IGNORE INTO processed_updates (update_id, processed_at) VALUES (?, ?)",
            (update_id, _now()),
        ) as cur:
            inserted = cur.rowcount == 1
        await self.conn.commit()
        return inserted

    async def prune_processed_updates(self, keep_days: int = 7) -> None:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=keep_days)).strftime(_TS_FORMAT)
        await self.conn.execute("DELETE FROM processed_updates WHERE processed_at < ?", (cutoff,))
        await self.conn.commit()

    # ------------------------------------------------------------------ posts / stats
    async def record_post(
        self,
        *,
        success: bool,
        admin_id: int | None,
        channel_id: int | None,
        message_id: int | None,
        url: str | None,
        error: str | None = None,
    ) -> None:
        await self.conn.execute(
            "INSERT INTO posts (created_at, status, admin_id, channel_id, message_id, url, error) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                _now(),
                "success" if success else "failed",
                admin_id,
                channel_id,
                message_id,
                url,
                self._clean(error) if error else None,
            ),
        )
        await self.conn.commit()

    async def get_stats(self) -> Stats:
        since = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime(_TS_FORMAT)
        async with self.conn.execute(
            """
            SELECT
                COALESCE(SUM(status = 'success'), 0),
                COALESCE(SUM(status = 'failed'), 0),
                COALESCE(SUM(status = 'success' AND created_at >= ?), 0),
                COALESCE(SUM(status = 'failed' AND created_at >= ?), 0),
                MAX(CASE WHEN status = 'success' THEN created_at END),
                MAX(CASE WHEN status = 'failed' THEN created_at END)
            FROM posts
            """,
            (since, since),
        ) as cur:
            row = await cur.fetchone()
        return Stats(int(row[0]), int(row[1]), int(row[2]), int(row[3]), row[4], row[5])

    # ------------------------------------------------------------------ error log
    async def log_error(self, context: str, message: str) -> None:
        await self.conn.execute(
            "INSERT INTO error_log (created_at, context, message) VALUES (?, ?, ?)",
            (_now(), self._clean(context, 100), self._clean(message)),
        )
        await self.conn.execute(
            "DELETE FROM error_log WHERE id <= (SELECT MAX(id) FROM error_log) - ?",
            (_MAX_ERROR_ROWS,),
        )
        await self.conn.commit()

    async def recent_errors(self, limit: int = 3) -> list[tuple[str, str, str]]:
        async with self.conn.execute(
            "SELECT created_at, context, message FROM error_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ) as cur:
            return [(a, b, c) for a, b, c in await cur.fetchall()]
