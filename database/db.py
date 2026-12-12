import sqlite3
from contextlib import contextmanager

from config import DB_PATH, DEFAULT_ROOMS

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'citizen' CHECK (role IN ('citizen', 'censor')),
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS rooms (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

-- A forum message has room_id; a private message has recipient_id.
CREATE TABLE IF NOT EXISTS messages (
    id           INTEGER PRIMARY KEY,
    room_id      INTEGER REFERENCES rooms(id),
    sender_id    INTEGER NOT NULL REFERENCES users(id),
    recipient_id INTEGER REFERENCES users(id),
    text         TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    CHECK ((room_id IS NULL) != (recipient_id IS NULL))
);

CREATE TABLE IF NOT EXISTS bans (
    user_id    INTEGER PRIMARY KEY REFERENCES users(id),
    banned_by  INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""


@contextmanager
def connect():
    """Open a connection, commit on success, and always close it."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT OR IGNORE INTO rooms (name) VALUES (?)",
            [(name,) for name in DEFAULT_ROOMS],
        )


if __name__ == "__main__":
    init_db()
    print(f"Database ready: {DB_PATH}")