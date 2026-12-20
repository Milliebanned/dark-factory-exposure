"""SQLite holds every record and every remembered reply.

A write and the reply that reports it are one transaction, synced to disk before the
reply is sent, so a hard kill can never separate them.
"""

import json
import sqlite3
import zlib
from contextlib import closing

from .state import KINDS

_SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    kind TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
    PRIMARY KEY (kind, key)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS replies (
    caller TEXT NOT NULL, key TEXT NOT NULL, path TEXT NOT NULL,
    body TEXT NOT NULL, status INTEGER NOT NULL, response BLOB NOT NULL,
    PRIMARY KEY (caller, key));
"""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class Store:
    def __init__(self, path):
        self.path = path
        self.db = self._connect()
        self.db.executescript(_SCHEMA)

    def _connect(self):
        db = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False, timeout=10)
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def load(self):
        rows = []
        for kind in KINDS:
            found = self.db.execute("SELECT key, value FROM records WHERE kind = ?", (kind,))
            rows.extend((kind, key, json.loads(value)) for key, value in found)
        return rows

    def reply(self, caller, key):
        found = self.db.execute(
            "SELECT path, body, status, response FROM replies WHERE caller = ? AND key = ?", (caller, key)
        ).fetchone()
        return found and (*found[:3], zlib.decompress(found[3]).decode("ascii"))

    def commit(self, records, reply=None):
        with self._transaction():
            for kind, key, value in records:
                if value is None:
                    self.db.execute("DELETE FROM records WHERE kind = ? AND key = ?", (kind, key))
                else:
                    self.db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?)", (kind, key, canonical(value)))
            if reply is not None:
                *head, response = reply
                packed = zlib.compress(response.encode("ascii"), 1)
                self.db.execute("INSERT INTO replies VALUES (?, ?, ?, ?, ?, ?)", (*head, packed))

    def replace(self, records, replies):
        """Swap the whole content; `records` holds (kind, key, value) triples."""
        with self._transaction():
            self.db.execute("DELETE FROM records")
            self.db.execute("DELETE FROM replies")
            self.db.executemany(
                "INSERT INTO records VALUES (?, ?, ?)",
                ((kind, key, canonical(value)) for kind, key, value in records),
            )
            self.db.executemany("INSERT INTO replies VALUES (?, ?, ?, ?, ?, ?)", replies)

    def snapshot(self):
        """All rows as of one moment, read without holding up writers."""
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            records = db.execute("SELECT kind, key, value FROM records").fetchall()
            replies = db.execute("SELECT caller, key, path, body, status, response FROM replies").fetchall()
            db.execute("COMMIT")
        return records, replies

    def _transaction(self):
        return _Transaction(self.db)


class _Transaction:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        self.db.execute("BEGIN IMMEDIATE")

    def __exit__(self, kind, _error, _trace):
        if kind is None:
            try:
                self.db.execute("COMMIT")
                return
            except sqlite3.Error:
                self.db.execute("ROLLBACK")
                raise
        self.db.execute("ROLLBACK")
