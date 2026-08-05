"""
SQLite persistence layer for the URL shortener.

Prototype trade-off: SQLite instead of Postgres, and an in-process queue
instead of Kafka, so the whole thing runs with zero external infrastructure.
See ARCHITECTURE.md for the documented production-target substitution.

Note on DB_PATH: functions read module.DB_PATH at call time (not as a
baked-in default argument) so tests can monkeypatch db.DB_PATH once and have
it take effect everywhere, including in calls made from other modules
(e.g. product/app.py) that hold a reference to this module.
"""
from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).parent / "shortener.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS url_mapping (
    code        TEXT PRIMARY KEY,
    target_url  TEXT NOT NULL,
    created_at  REAL NOT NULL,
    expires_at  REAL,
    is_vanity   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS click_event (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT NOT NULL,
    ts          REAL NOT NULL,
    referrer    TEXT,
    FOREIGN KEY (code) REFERENCES url_mapping(code)
);

CREATE INDEX IF NOT EXISTS idx_click_event_code ON click_event(code);
"""


@contextmanager
def get_conn(db_path=None):
    path = db_path if db_path is not None else DB_PATH
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path=None):
    with get_conn(db_path) as conn:
        conn.executescript(SCHEMA)


def insert_mapping(code, target_url, expires_at, is_vanity, db_path=None):
    with get_conn(db_path) as conn:
        conn.execute(
            "INSERT INTO url_mapping (code, target_url, created_at, expires_at, is_vanity) "
            "VALUES (?, ?, ?, ?, ?)",
            (code, target_url, time.time(), expires_at, int(is_vanity)),
        )


def get_mapping(code, db_path=None):
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM url_mapping WHERE code = ?", (code,)).fetchone()
        return dict(row) if row else None


def code_exists(code, db_path=None):
    return get_mapping(code, db_path) is not None


def record_click(code, referrer, db_path=None):
    with get_conn(db_path) as conn:
        conn.execute("INSERT INTO click_event (code, ts, referrer) VALUES (?, ?, ?)",
                     (code, time.time(), referrer))


def get_click_stats(code, db_path=None):
    with get_conn(db_path) as conn:
        total = conn.execute("SELECT COUNT(*) AS c FROM click_event WHERE code = ?", (code,)).fetchone()["c"]
        by_referrer = conn.execute(
            "SELECT COALESCE(referrer, 'direct') AS referrer, COUNT(*) AS c "
            "FROM click_event WHERE code = ? GROUP BY referrer", (code,)
        ).fetchall()
        return {
            "total_clicks": total,
            "by_referrer": {r["referrer"]: r["c"] for r in by_referrer},
        }
