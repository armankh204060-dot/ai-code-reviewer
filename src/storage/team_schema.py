"""Additive tenant foundation for the existing SQLite review database."""

from __future__ import annotations

import sqlite3


def migrate_team_schema(connection: sqlite3.Connection) -> None:
    """Create local ownership records and safely assign legacy reviews."""
    connection.execute("PRAGMA foreign_keys = ON")

    connection.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT,
            is_active INTEGER NOT NULL DEFAULT 1
                CHECK (is_active IN (0, 1)),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS teams (
            id TEXT PRIMARY KEY NOT NULL,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS team_memberships (
            user_id TEXT NOT NULL REFERENCES users(id),
            team_id TEXT NOT NULL REFERENCES teams(id),
            role TEXT NOT NULL CHECK (role IN ('admin', 'member')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, team_id)
        );
    """)

    columns = {
        row["name"]
        for row in connection.execute("PRAGMA table_info(reviews)")
    }

    if "user_id" not in columns:
        connection.execute("ALTER TABLE reviews ADD COLUMN user_id TEXT")

    if "team_id" not in columns:
        connection.execute("ALTER TABLE reviews ADD COLUMN team_id TEXT")

    connection.execute("""
        INSERT OR IGNORE INTO users (id, email)
        VALUES ('local-owner', 'local-owner@localhost')
    """)

    connection.execute("""
        INSERT OR IGNORE INTO teams (id, name)
        VALUES ('local-team', 'Local Workspace')
    """)

    connection.execute("""
        INSERT OR IGNORE INTO team_memberships (user_id, team_id, role)
        VALUES ('local-owner', 'local-team', 'admin')
    """)

    connection.execute("""
        UPDATE reviews
        SET user_id = 'local-owner', team_id = 'local-team'
        WHERE user_id IS NULL OR team_id IS NULL
    """)

    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_reviews_team_created
        ON reviews(team_id, created_at DESC)
    """)
