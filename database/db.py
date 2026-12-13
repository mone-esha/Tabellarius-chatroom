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
    id       INTEGER PRIMARY KEY,
    name     TEXT NOT NULL UNIQUE,
    owner_id INTEGER REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS messages (
    id           INTEGER PRIMARY KEY,
    room_id      INTEGER REFERENCES rooms(id),
    sender_id    INTEGER NOT NULL REFERENCES users(id),
    recipient_id INTEGER REFERENCES users(id),
    text         TEXT NOT NULL,
    created_at   TEXT NOT NULL,
    updated_at   TEXT,
    deleted      INTEGER NOT NULL DEFAULT 0,
    CHECK ((room_id IS NULL) != (recipient_id IS NULL))
);

CREATE TABLE IF NOT EXISTS bans (
    user_id    INTEGER PRIMARY KEY REFERENCES users(id),
    banned_by  INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE TABLE IF NOT EXISTS room_bans (
    room_id    INTEGER NOT NULL REFERENCES rooms(id),
    user_id    INTEGER NOT NULL REFERENCES users(id),
    banned_by  INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (room_id, user_id)
);
"""


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _column_exists(conn, table, column):
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r["name"] == column for r in rows)


def _migrate(conn):
    if not _column_exists(conn, "rooms", "owner_id"):
        conn.execute("ALTER TABLE rooms ADD COLUMN owner_id INTEGER REFERENCES users(id)")
    if not _column_exists(conn, "messages", "updated_at"):
        conn.execute("ALTER TABLE messages ADD COLUMN updated_at TEXT")
    if not _column_exists(conn, "messages", "deleted"):
        conn.execute("ALTER TABLE messages ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0")


def init_db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.executemany(
            "INSERT OR IGNORE INTO rooms (name) VALUES (?)",
            [(name,) for name in DEFAULT_ROOMS],
        )

def save_message(room, sender, text, created_at):
    with connect() as conn:
        cur= conn.execute(
            """INSERT INTO messages (room_id, sender_id, text, created_at)
               VALUES ((SELECT id FROM rooms WHERE name = ?),
                       (SELECT id FROM users WHERE username = ?), ?, ?)""",
            (room, sender, text, created_at),
        )
        return cur.lastrowid


def room_history(room, limit=HISTORY_LIMIT):
    with connect() as conn:
        rows= conn.execute(
            """SELECT messages.id, users.username AS sender,
                      CASE WHEN messages.deleted = 1 THEN '' ELSE messages.text END AS text,
                      messages.created_at, messages.updated_at, messages.deleted
               FROM messages
               JOIN users ON users.id = messages.sender_id
               JOIN rooms ON rooms.id = messages.room_id
               WHERE rooms.name = ?
               ORDER BY messages.id DESC
               LIMIT ?""",
            (room, limit),
        ).fetchall()
    return rows[::-1]


def get_message(msg_id):
    with connect() as conn:
        return conn.execute(
            """SELECT messages.id, messages.sender_id, messages.room_id,
                      messages.text, messages.deleted, users.username AS sender,
                      rooms.name AS room
               FROM messages
               JOIN users ON users.id = messages.sender_id
               LEFT JOIN rooms ON rooms.id = messages.room_id
               WHERE messages.id = ?""",
            (msg_id,),
        ).fetchone()


def edit_message(msg_id, sender, new_text):
    """Edit a message. Only the original sender may edit. Returns the updated row or None."""
    with connect() as conn:
        row = conn.execute(
            """SELECT messages.id, messages.sender_id, messages.deleted,
                      users.username AS sender
               FROM messages JOIN users ON users.id = messages.sender_id
               WHERE messages.id = ?""",
            (msg_id,),
        ).fetchone()
        if row is None or row["deleted"]:
            return None
        if row["sender"].lower() != sender.lower():
            return None
        conn.execute(
            "UPDATE messages SET text = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id = ?",
            (new_text, msg_id),
        )
        return conn.execute(
            """SELECT messages.id, users.username AS sender, messages.text,
                      messages.created_at, messages.updated_at
               FROM messages JOIN users ON users.id = messages.sender_id
               WHERE messages.id = ?""",
            (msg_id,),
        ).fetchone()


def delete_message(msg_id, by, is_global_censor, is_room_owner):
    with connect() as conn:
        row = conn.execute(
            """SELECT messages.id, messages.deleted, users.username AS sender,
                      rooms.name AS room
               FROM messages
               JOIN users ON users.id = messages.sender_id
               LEFT JOIN rooms ON rooms.id = messages.room_id
               WHERE messages.id = ?""",
            (msg_id,),
        ).fetchone()
        if row is None or row["deleted"]:
            return None
        is_sender = row["sender"].lower() == by.lower()
        if not (is_sender or is_global_censor or is_room_owner):
            return None
        conn.execute(
            "UPDATE messages SET deleted = 1, text = '' WHERE id = ?", (msg_id,)
        )
        return row


# ---------- rooms ----------

def list_rooms():
    """Return list of {name, owner} dicts (owner may be None)."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT rooms.name, users.username AS owner
               FROM rooms LEFT JOIN users ON users.id = rooms.owner_id
               ORDER BY rooms.id"""
        ).fetchall()
    return [{"name": r["name"], "owner": r["owner"]} for r in rows]


def room_names():
    return [r["name"] for r in list_rooms()]


def add_room(name, owner_username=None):
    """Create a room owned by owner_username. Returns True if created."""
    with connect() as conn:
        owner_id = None
        if owner_username:
            row = conn.execute(
                "SELECT id FROM users WHERE username = ?", (owner_username,)
            ).fetchone()
            if row is None:
                return False
            owner_id = row["id"]
        cur = conn.execute(
            "INSERT OR IGNORE INTO rooms (name, owner_id) VALUES (?, ?)",
            (name, owner_id),
        )
        return cur.rowcount == 1


def room_owner(room):
    with connect() as conn:
        row = conn.execute(
            """SELECT users.username AS owner
               FROM rooms LEFT JOIN users ON users.id = rooms.owner_id
               WHERE rooms.name = ?""",
            (room,),
        ).fetchone()
    return row["owner"] if row else None


def is_room_owner(room, username):
    owner = room_owner(room)
    return owner is not None and owner.lower() == username.lower()


def hash_password(password, salt=None):
    salt = salt or os.urandom(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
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
        user = conn.execute(
            "SELECT username, password_hash, role FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    if user is None:
        return None
    try:
        salt_hex, _, _ = user["password_hash"].partition("$")
        if not salt_hex:
            return None
        salt = bytes.fromhex(salt_hex)
    except ValueError:
        return None
    if hmac.compare_digest(hash_password(password, salt), user["password_hash"]):
        return user
    return None


def make_censor(username):
    with connect() as conn:
        cur= conn.execute(
            "UPDATE users SET role = 'censor' WHERE username = ?", (username,)
        )
        return cur.rowcount == 1


def find_user(username):
    with connect() as conn:
        return conn.execute(
            "SELECT id, username, role FROM users WHERE username = ?", (username,)
        ).fetchone()



def ban_user(room, username, banned_by):
    """Ban username from room. Returns True if a new row was created."""
    with connect() as conn:
        target = conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        censor = conn.execute("SELECT id FROM users WHERE username = ?", (banned_by,)).fetchone()
        r = conn.execute("SELECT id FROM rooms WHERE name = ?", (room,)).fetchone()
        if target is None or censor is None or r is None:
            return False
        cur = conn.execute(
            "INSERT OR IGNORE INTO room_bans (room_id, user_id, banned_by) VALUES (?, ?, ?)",
            (r["id"], target["id"], censor["id"]),
        )
        return cur.rowcount == 1


def is_banned_in(room, username):
    with connect() as conn:
        return conn.execute(
            """SELECT 1 FROM room_bans
               JOIN users ON users.id = room_bans.user_id
               JOIN rooms ON rooms.id = room_bans.room_id
               WHERE rooms.name = ? AND users.username = ?""",
            (room, username),
        ).fetchone() is not None


def pardon(room, username):
    with connect() as conn:
        cur = conn.execute(
            """DELETE FROM room_bans
               WHERE room_id = (SELECT id FROM rooms WHERE name = ?)
                 AND user_id = (SELECT id FROM users WHERE username = ?)""",
            (room, username),
        )
        return cur.rowcount == 1


def banned_rooms_for(username):
    """Names of rooms the user is banned from."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT rooms.name FROM room_bans
               JOIN users ON users.id = room_bans.user_id
               JOIN rooms ON rooms.id = room_bans.room_id
               WHERE users.username = ?""",
            (username,),
        ).fetchall()
    return [r["name"] for r in rows]


if __name__ == "__main__":
    init_db()
    if len(sys.argv) == 3 and sys.argv[1] == "censor":
        done = make_censor(sys.argv[2])
        print("Censor appointed" if done else "No such user. Register first.")
    elif len(sys.argv) == 4 and sys.argv[1] == "pardon":
        print("Exile lifted" if pardon(sys.argv[2], sys.argv[3]) else "Not exiled")
    else:
        print(f"Database ready: {DB_PATH}")