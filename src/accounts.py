from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4


@dataclass(frozen=True)
class Account:
    id: str
    email: str
    role: str
    name: str = ""
    username: str = ""


class AccountService:
    """Local SQLite account registration and password authentication."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def _connect(self):
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize(self) -> None:
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT,
                    is_active INTEGER NOT NULL DEFAULT 1
                        CHECK (is_active IN (0, 1)),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            columns = {
                row["name"] for row in db.execute("PRAGMA table_info(users)")
            }
            if "name" not in columns:
                db.execute(
                    "ALTER TABLE users ADD COLUMN name TEXT NOT NULL DEFAULT ''"
                )
            if "username" not in columns:
                db.execute("ALTER TABLE users ADD COLUMN username TEXT")

            db.execute("""
                CREATE TABLE IF NOT EXISTS teams (
                    id TEXT PRIMARY KEY NOT NULL,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS team_memberships (
                    user_id TEXT NOT NULL REFERENCES users(id),
                    team_id TEXT NOT NULL REFERENCES teams(id),
                    role TEXT NOT NULL CHECK (role IN ('admin', 'member')),
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (user_id, team_id)
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS login_events (
                    id TEXT PRIMARY KEY NOT NULL,
                    user_id TEXT NOT NULL REFERENCES users(id),
                    logged_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            db.execute(
                "INSERT OR IGNORE INTO teams (id, name) VALUES (?, ?)",
                ("local-team", "Local Workspace"),
            )

            # Preserve existing accounts; give legacy users a display name
            # and a unique username without changing their password hashes.
            existing = db.execute("""
                SELECT id, email, name, username
                FROM users ORDER BY created_at, id
            """).fetchall()

            used = {
                str(row["username"]).casefold()
                for row in existing
                if row["username"]
            }

            for row in existing:
                email = row["email"]
                local = email.split("@", 1)[0]
                base = re.sub(r"[^a-zA-Z0-9_.-]", "", local).lower()
                if len(base) < 3:
                    base = "user_" + uuid4().hex[:8]

                username = row["username"]
                if not username:
                    candidate = base
                    suffix = 1
                    while candidate.casefold() in used:
                        suffix += 1
                        candidate = f"{base}{suffix}"
                    username = candidate
                    used.add(candidate.casefold())

                name = row["name"] or local.replace(".", " ").replace("_", " ").title()
                db.execute(
                    "UPDATE users SET name = ?, username = ? WHERE id = ?",
                    (name, username, row["id"]),
                )

            db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_nocase
                ON users(username COLLATE NOCASE)
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS idx_login_events_user_time
                ON login_events(user_id, logged_at DESC)
            """)

    @staticmethod
    def _hash_password(password: str) -> str:
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, 600_000
        )
        return f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"

    @staticmethod
    def _verify_password(password: str, encoded: str) -> bool:
        try:
            algorithm, iterations, salt_hex, digest_hex = encoded.split("$")
            if algorithm != "pbkdf2_sha256":
                return False
            candidate = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                bytes.fromhex(salt_hex),
                int(iterations),
            )
            return hmac.compare_digest(candidate.hex(), digest_hex)
        except (ValueError, TypeError):
            return False

    def register(
        self,
        email: str,
        password: str,
        name: str = "",
        username: str = "",
    ) -> Account:
        email = email.strip().lower()
        name = name.strip()
        username = username.strip().lower()

        if "@" not in email or len(email) > 254:
            raise ValueError("Enter a valid email address.")
        if len(password) < 10:
            raise ValueError("Password must contain at least 10 characters.")
        if not name or len(name) > 100:
            raise ValueError("Enter your name (maximum 100 characters).")
        if not re.fullmatch(r"[a-zA-Z0-9_.-]{3,30}", username):
            raise ValueError(
                "Username must be 3-30 characters: letters, numbers, dot, _ or -."
            )

        account_id = uuid4().hex
        configured_admin = os.getenv("AICR_ADMIN_EMAIL", "").strip().lower()
        role = "admin" if configured_admin and email == configured_admin else "member"
        password_hash = self._hash_password(password)

        try:
            with self._connect() as db:
                db.execute(
                    """
                    INSERT INTO users
                        (id, email, password_hash, name, username)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (account_id, email, password_hash, name, username),
                )
                db.execute(
                    """INSERT INTO team_memberships (user_id, team_id, role)
                       VALUES (?, 'local-team', ?)""",
                    (account_id, role),
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError(
                "This email or username is already registered."
            ) from exc

        return Account(account_id, email, role, name, username)

    def authenticate(self, identifier: str, password: str) -> Account | None:
        identifier = identifier.strip().lower()

        with self._connect() as db:
            row = db.execute(
                """
                SELECT u.id, u.email, u.name, u.username,
                       u.password_hash, u.is_active, m.role
                FROM users u
                JOIN team_memberships m ON m.user_id = u.id
                WHERE (lower(u.email) = ? OR lower(u.username) = ?)
                  AND m.team_id = 'local-team'
                """,
                (identifier, identifier),
            ).fetchone()

            if (
                row is None
                or not row["is_active"]
                or not row["password_hash"]
                or not self._verify_password(password, row["password_hash"])
            ):
                return None

            db.execute(
                "INSERT INTO login_events (id, user_id) VALUES (?, ?)",
                (uuid4().hex, row["id"]),
            )

        configured_admin = os.getenv("AICR_ADMIN_EMAIL", "").strip().lower()
        role = (
            "admin"
            if configured_admin and row["email"].lower() == configured_admin
            else "member"
        )
        return Account(
            row["id"], row["email"], role, row["name"], row["username"]
        )

    def authenticate_username(
        self, username: str, password: str
    ) -> Account | None:
        """Authenticate using username and password."""
        username = username.strip().lower()

        if not username or not password:
            return None

        with self._connect() as db:
            row = db.execute(
                """
                SELECT u.id, u.email, u.name, u.username,
                       u.password_hash, u.is_active, m.role
                FROM users u
                JOIN team_memberships m ON m.user_id = u.id
                WHERE (lower(u.username) = ? OR lower(u.email) = ?)
                  AND m.team_id = 'local-team'
                """,
                (username, username),
            ).fetchone()

            if (
                row is None
                or not row["is_active"]
                or not row["password_hash"]
                or not self._verify_password(password, row["password_hash"])
            ):
                return None

            db.execute(
                "INSERT INTO login_events (id, user_id) VALUES (?, ?)",
                (uuid4().hex, row["id"]),
            )

        configured_admin = os.getenv("AICR_ADMIN_EMAIL", "").strip().lower()
        role = (
            "admin"
            if configured_admin and row["email"].lower() == configured_admin
            else "member"
        )
        return Account(
            row["id"], row["email"], role, row["name"], row["username"]
        )

    def admin_metrics(self) -> dict[str, int]:
        """Workspace-wide metrics; call only from the admin interface."""
        with self._connect() as db:
            users = db.execute(
                "SELECT COUNT(*) FROM users WHERE is_active = 1"
            ).fetchone()[0]
            reviews = db.execute(
                "SELECT COUNT(*) FROM reviews"
            ).fetchone()[0]
            logins = db.execute(
                "SELECT COUNT(*) FROM login_events"
            ).fetchone()[0]
        return {
            "total_users": int(users),
            "total_reviews": int(reviews),
            "total_logins": int(logins),
        }

    def list_users(self) -> list[dict[str, object]]:
        """Return safe account metadata; never return password hashes."""
        with self._connect() as db:
            rows = db.execute("""
                SELECT
                    u.id,
                    u.name,
                    u.username,
                    u.email,
                    COALESCE(m.role, 'member') AS role,
                    u.is_active,
                    u.created_at,
                    COUNT(DISTINCT r.id) AS review_count,
                    COUNT(DISTINCT l.id) AS login_count,
                    MAX(l.logged_at) AS last_login
                FROM users u
                LEFT JOIN team_memberships m
                    ON m.user_id = u.id AND m.team_id = 'local-team'
                LEFT JOIN reviews r ON r.user_id = u.id
                LEFT JOIN login_events l ON l.user_id = u.id
                GROUP BY u.id, u.name, u.username, u.email,
                         m.role, u.is_active, u.created_at
                ORDER BY u.created_at DESC
            """).fetchall()
        return [dict(row) for row in rows]
