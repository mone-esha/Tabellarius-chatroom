import hashlib
import hmac
import os
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path

from config import DB_PATH, DEFAULT_ROOMS, HISTORY_LIMIT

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
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.executemany(
            "INSERT OR IGNORE INTO rooms (name) VALUES (?)",
            [(name,) for name in DEFAULT_ROOMS],
        )

def save_message(room, sender, text, created_at):
    with connect() as conn:
        conn.execute(
            """INSERT INTO messages (room_id, sender_id, text, created_at)
               VALUES ((SELECT id FROM rooms WHERE name = ?),
                       (SELECT id FROM users WHERE username = ?), ?, ?)""",
            (room, sender, text, created_at),
        )


def room_history(room, limit=HISTORY_LIMIT):
    """Return the newest messages of a forum, oldest first."""
    with connect() as conn:
        rows= conn.execute(
            """SELECT users.username AS sender, messages.text, messages.created_at
               FROM messages
               JOIN users ON users.id = messages.sender_id
               JOIN rooms ON rooms.id = messages.room_id
               WHERE rooms.name = ?
               ORDER BY messages.id DESC
               LIMIT ?""",
            (room, limit),
        ).fetchall()
    return rows[::-1]

def list_rooms():
    with connect() as conn:
        return [row["name"] for row in conn.execute("SELECT name FROM rooms ORDER BY id")]


def add_room(name):
    with connect() as conn:
        conn.execute("INSERT OR IGNORE INTO rooms (name) VALUES (?)", (name,))


def hash_password(password, salt=None):
    salt= salt or os.urandom(16)
    digest= hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def create_user(username, password):
    try:
        with connect() as conn:
            conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (username, hash_password(password)),
            )
        return True
    except sqlite3.IntegrityError:
        return False


def check_login(username, password):
    with connect() as conn:
        user= conn.execute(
            "SELECT username, password_hash, role FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    if user is None:
        return None
    try:
        salt_hex, _, _ = user["password_hash"].partition("$")
        if not salt_hex:
            return None
        salt= bytes.fromhex(salt_hex)
    except ValueError:
        return None
    if hmac.compare_digest(hash_password(password, salt), user["password_hash"]):
        return user
    return None


def make_censor(username):
    with connect() as conn:
        cursor= conn.execute(
            "UPDATE users SET role = 'censor' WHERE username = ?", (username,)
        )
        return cursor.rowcount==1


def find_user(username):
    with connect() as conn:
        return conn.execute(
            "SELECT id, username, role FROM users WHERE username = ?", (username,)
        ).fetchone()


def ban_user(username, banned_by):
    with connect() as conn:
        target= conn.execute(
            "SELECT id FROM users WHERE username = ?", (username,)
        ).fetchone()
        censor= conn.execute(
            "SELECT id FROM users WHERE username = ?", (banned_by,)
        ).fetchone()
        if target is None or censor is None:
            return False
        cursor= conn.execute(
            "INSERT OR IGNORE INTO bans (user_id, banned_by) VALUES (?, ?)",
            (target["id"], censor["id"]),
        )
        return cursor.rowcount==1


def is_banned(username):
    with connect() as conn:
        return conn.execute(
            """SELECT 1 FROM bans JOIN users ON users.id = bans.user_id
               WHERE users.username = ?""",
            (username,),
        ).fetchone() is not None


def pardon(username):
    with connect() as conn:
        cursor= conn.execute(
            "DELETE FROM bans WHERE user_id = (SELECT id FROM users WHERE username = ?)",
            (username,),
        )
        return cursor.rowcount==1


if __name__=="__main__":
    init_db()
    if len(sys.argv)==3 and sys.argv[1]=="censor":
        done= make_censor(sys.argv[2])
        print("Censor appointed" if done else "No such user. Register first.")
    elif len(sys.argv)==3 and sys.argv[1]=="pardon":
        print("Exile lifted" if pardon(sys.argv[2]) else "That user is not exiled")
    else:
        print(f"Database ready: {DB_PATH}")