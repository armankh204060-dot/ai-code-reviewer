"""Atomic per-user Gemini quota and API key pool."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
import time
from datetime import date
from pathlib import Path


class QuotaExceeded(RuntimeError):
    """Raised when a user or global Gemini quota is exhausted."""


class GeminiQuotaManager:
    def __init__(
        self,
        database: str | Path = "data/gemini_usage.db",
        daily_user_limit: int | None = None,
        daily_global_limit: int | None = None,
    ) -> None:
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.daily_user_limit = daily_user_limit or int(
            os.getenv("GEMINI_DAILY_USER_LIMIT", "30")
        )
        self.daily_global_limit = daily_global_limit or int(
            os.getenv("GEMINI_DAILY_GLOBAL_LIMIT", "300")
        )
        self._lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            str(self.database), timeout=20, isolation_level=None
        )
        connection.execute("PRAGMA busy_timeout=20000")
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _initialize(self) -> None:
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS gemini_usage (
                    usage_date TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    requests INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (usage_date, user_id)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS gemini_global_usage (
                    usage_date TEXT PRIMARY KEY,
                    requests INTEGER NOT NULL DEFAULT 0
                )
            """)

    def reserve(self, user_id: str) -> None:
        """Atomically reserve one logical AI request."""
        identity = str(user_id or "anonymous")[:200]
        today = date.today().isoformat()

        with self._lock, self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = db.execute(
                    "SELECT requests FROM gemini_usage "
                    "WHERE usage_date=? AND user_id=?",
                    (today, identity),
                ).fetchone()
                user_count = row[0] if row else 0

                row = db.execute(
                    "SELECT requests FROM gemini_global_usage WHERE usage_date=?",
                    (today,),
                ).fetchone()
                global_count = row[0] if row else 0

                if user_count >= self.daily_user_limit:
                    raise QuotaExceeded(
                        f"Daily AI request limit reached ({self.daily_user_limit})."
                    )
                if global_count >= self.daily_global_limit:
                    raise QuotaExceeded(
                        "The shared daily AI request budget has been reached."
                    )

                db.execute(
                    "INSERT INTO gemini_usage "
                    "(usage_date,user_id,requests) VALUES(?,?,1) "
                    "ON CONFLICT(usage_date,user_id) "
                    "DO UPDATE SET requests=requests+1",
                    (today, identity),
                )
                db.execute(
                    "INSERT INTO gemini_global_usage "
                    "(usage_date,requests) VALUES(?,1) "
                    "ON CONFLICT(usage_date) "
                    "DO UPDATE SET requests=requests+1",
                    (today,),
                )
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise

    def usage(self, user_id: str) -> dict[str, int]:
        today = date.today().isoformat()
        with self._connect() as db:
            row = db.execute(
                "SELECT requests FROM gemini_usage "
                "WHERE usage_date=? AND user_id=?",
                (today, str(user_id or "anonymous")[:200]),
            ).fetchone()
            total = db.execute(
                "SELECT requests FROM gemini_global_usage WHERE usage_date=?",
                (today,),
            ).fetchone()
        return {
            "user_requests": row[0] if row else 0,
            "user_limit": self.daily_user_limit,
            "global_requests": total[0] if total else 0,
            "global_limit": self.daily_global_limit,
        }

    def usage_for_users(self, user_ids: list[str]) -> dict[str, dict[str, int]]:
        """Fetch today's Gemini usage for multiple users in one query."""
        normalized_ids = list(dict.fromkeys(
            str(user_id or "anonymous")[:200] for user_id in user_ids
        ))
        if not normalized_ids:
            return {}

        today = date.today().isoformat()
        placeholders = ",".join("?" for _ in normalized_ids)

        with self._connect() as db:
            rows = db.execute(
                "SELECT user_id, requests FROM gemini_usage "
                f"WHERE usage_date=? AND user_id IN ({placeholders})",
                [today, *normalized_ids],
            ).fetchall()

            total_row = db.execute(
                "SELECT requests FROM gemini_global_usage WHERE usage_date=?",
                (today,),
            ).fetchone()

        counts = {str(row[0]): int(row[1]) for row in rows}
        global_requests = int(total_row[0]) if total_row else 0

        return {
            user_id: {
                "user_requests": counts.get(user_id, 0),
                "user_limit": self.daily_user_limit,
                "global_requests": global_requests,
                "global_limit": self.daily_global_limit,
            }
            for user_id in normalized_ids
        }


class GeminiKeyPool:
    """Loads distinct keys from GEMINI_API_KEYS or GEMINI_API_KEY."""

    def __init__(self) -> None:
        raw = os.getenv("GEMINI_API_KEYS", "")
        keys = [item.strip() for item in raw.replace(";", ",").split(",")]
        single = os.getenv("GEMINI_API_KEY", "").strip()
        if single:
            keys.append(single)

        seen: set[str] = set()
        self._keys = []
        for key in keys:
            if key and key not in seen:
                seen.add(key)
                self._keys.append(key)

        self._cooldowns: dict[str, float] = {}
        self._index = 0
        self._lock = threading.Lock()

    def available_keys(self) -> list[str]:
        now = time.monotonic()
        with self._lock:
            ready = [
                key for key in self._keys
                if self._cooldowns.get(hashlib.sha256(key.encode()).hexdigest(), 0)
                <= now
            ]
            if not ready:
                return []
            start = self._index % len(ready)
            ordered = ready[start:] + ready[:start]
            self._index += 1
            return ordered

    def cool_down(self, key: str, seconds: int = 60) -> None:
        fingerprint = hashlib.sha256(key.encode()).hexdigest()
        with self._lock:
            self._cooldowns[fingerprint] = time.monotonic() + max(1, seconds)

    def count(self) -> int:
        return len(self._keys)
