import sqlite3
from contextlib import closing
from pathlib import Path

DB_PATH = Path(__file__).with_name("auth.db")


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with closing(_conn()) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'public',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        c.commit()


def _one(sql, args=()):
    with closing(_conn()) as c:
        r = c.execute(sql, args).fetchone()
        return dict(r) if r else None


def get_user(user_id):
    return _one("SELECT * FROM users WHERE id = ?", (user_id,))


def get_user_by_name(username):
    return _one("SELECT * FROM users WHERE username = ?", (username,))


def create_user(username, password_hash, role="public"):
    with closing(_conn()) as c:
        c.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
                  (username, password_hash, role))
        c.commit()


def set_password_and_role(username, password_hash, role):
    with closing(_conn()) as c:
        c.execute("UPDATE users SET password_hash = ?, role = ? WHERE username = ?",
                  (password_hash, role, username))
        c.commit()