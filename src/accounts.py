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
        connection.execute('PRAGMA foreign_keys = ON')
        connection.execute('PRAGMA busy_timeout = 10000')
        return connection

    def initialize(self) -> None:
        with self._connect() as db:
            if str(self.db_path) != ':memory:':
                db.execute('PRAGMA journal_mode = WAL')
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

        role = row["role"]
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

        role = row["role"]
        return Account(
            row["id"], row["email"], role, row["name"], row["username"]
        )

    # AICR_ACCOUNT_SECURITY_V2
    def _require_admin(self, db, actor_id: str) -> None:
        """Require an active administrator in the local workspace."""
        row = db.execute(
            """
            SELECT m.role
            FROM team_memberships AS m
            INNER JOIN users AS u ON u.id = m.user_id
            WHERE m.user_id = ?
              AND m.team_id = 'local-team'
              AND u.is_active = 1
            """,
            (actor_id,),
        ).fetchone()

        if row is None or row["role"] != "admin":
            raise PermissionError(
                "Active administrator permission is required."
            )

    def update_user_status(
        self, actor_id: str, target_user_id: str, is_active: bool
    ) -> None:
        """Allow an administrator to activate or deactivate a member."""
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require_admin(db, actor_id)

            target = db.execute(
                """
                SELECT u.id, u.is_active, m.role
                FROM users u
                JOIN team_memberships m ON m.user_id = u.id
                WHERE u.id = ? AND m.team_id = 'local-team'
                """,
                (target_user_id,),
            ).fetchone()

            if target is None:
                raise ValueError("User was not found.")

            if not is_active and target["role"] == "admin":
                remaining = db.execute(
                    """
                    SELECT COUNT(*)
                    FROM users u
                    JOIN team_memberships m ON m.user_id = u.id
                    WHERE m.team_id = 'local-team'
                      AND m.role = 'admin'
                      AND u.is_active = 1
                      AND u.id != ?
                    """,
                    (target_user_id,),
                ).fetchone()[0]

                if int(remaining) == 0:
                    raise ValueError("The last active administrator cannot be deactivated.")

            db.execute(
                "UPDATE users SET is_active = ? WHERE id = ?",
                (int(is_active), target_user_id),
            )

    def update_user_role(
        self, actor_id: str, target_user_id: str, role: str
    ) -> None:
        """Allow an administrator to change a member's workspace role."""
        if role not in {"admin", "member"}:
            raise ValueError("Role must be admin or member.")

        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._require_admin(db, actor_id)

            target = db.execute(
                """
                SELECT u.id, u.is_active, m.role
                FROM users u
                JOIN team_memberships m ON m.user_id = u.id
                WHERE u.id = ? AND m.team_id = 'local-team'
                """,
                (target_user_id,),
            ).fetchone()

            if target is None:
                raise ValueError("User was not found.")

            if (
                target["role"] == "admin"
                and role != "admin"
                and target["is_active"]
            ):
                remaining = db.execute(
                    """
                    SELECT COUNT(*)
                    FROM users u
                    JOIN team_memberships m ON m.user_id = u.id
                    WHERE m.team_id = 'local-team'
                      AND m.role = 'admin'
                      AND u.is_active = 1
                      AND u.id != ?
                    """,
                    (target_user_id,),
                ).fetchone()[0]

                if int(remaining) == 0:
                    raise ValueError("The last active administrator cannot be demoted.")

            db.execute(
                """
                UPDATE team_memberships
                SET role = ?
                WHERE user_id = ? AND team_id = 'local-team'
                """,
                (role, target_user_id),
            )

    def admin_metrics(self, actor_id: str) -> dict[str, int]:
        """Return workspace metrics for an active administrator."""
        with self._connect() as db:
            self._require_admin(db, actor_id)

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

    def get_account(self, user_id: str) -> Account | None:
        """Return the current active account and database membership role."""
        with self._connect() as db:
            row = db.execute(
                """
                SELECT u.id, u.email, u.name, u.username, m.role
                FROM users u
                JOIN team_memberships m ON m.user_id = u.id
                WHERE u.id = ?
                  AND m.team_id = 'local-team'
                  AND u.is_active = 1
                """,
                (user_id,),
            ).fetchone()

        if row is None:
            return None

        return Account(
            id=str(row["id"]),
            email=str(row["email"]),
            role=str(row["role"]),
            name=str(row["name"] or ""),
            username=str(row["username"] or ""),
        )

    def list_users(self, actor_id: str) -> list[dict[str, object]]:
        """Return safe account metadata for an active administrator."""
        with self._connect() as db:
            self._require_admin(db, actor_id)

            rows = db.execute(
                """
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
                FROM users AS u
                LEFT JOIN team_memberships AS m
                    ON m.user_id = u.id
                    AND m.team_id = 'local-team'
                LEFT JOIN reviews AS r ON r.user_id = u.id
                LEFT JOIN login_events AS l ON l.user_id = u.id
                GROUP BY
                    u.id, u.name, u.username, u.email,
                    m.role, u.is_active, u.created_at
                ORDER BY u.created_at DESC
                """
            ).fetchall()

        return [dict(row) for row in rows]
