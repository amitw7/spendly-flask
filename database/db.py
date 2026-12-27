import sqlite3
from datetime import date

from flask import current_app, g
from werkzeug.security import generate_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS expenses (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    amount      INTEGER NOT NULL CHECK (amount > 0),  -- in paise
    category    TEXT NOT NULL,
    date        TEXT NOT NULL,                        -- YYYY-MM-DD
    description TEXT NOT NULL DEFAULT ''
);
"""


def get_db():
    """Return this request's SQLite connection."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    get_db().executescript(SCHEMA)


def seed_db():
    """Insert a demo account with sample expenses, once."""
    db = get_db()
    if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        return
    with db:
        user_id = db.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Demo User", "demo@example.com", generate_password_hash("demo-password")),
        ).lastrowid
        month = date.today().strftime("%Y-%m")
        db.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description)"
            " VALUES (?, ?, ?, ?, ?)",
            [
                (user_id, 450000, "Bills", f"{month}-01", "Electricity"),
                (user_id, 320000, "Food", f"{month}-01", "Groceries"),
                (user_id, 205000, "Health", f"{month}-01", "Pharmacy"),
                (user_id, 180000, "Transport", f"{month}-01", "Fuel"),
            ],
        )
