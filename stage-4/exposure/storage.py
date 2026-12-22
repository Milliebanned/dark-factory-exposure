"""SQLite holds every record and every remembered reply.

A write and the reply that reports it are one transaction, synced to disk before the
reply is sent, so a hard kill can never separate them. A remembered reply is kept as the
JSON row an export carries, so that an export is a concatenation SQLite does itself.
"""

import base64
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
    caller TEXT NOT NULL, key TEXT NOT NULL, row TEXT NOT NULL,
    PRIMARY KEY (caller, key));
"""

# Record keys are ids, names, versions, digests and day numbers, none of which holds a
# character JSON would escape; values are stored as canonical JSON already.
_RECORD_ROWS = """SELECT CAST(group_concat('["' || kind || '","' || key || '",' || value || ']') AS BLOB)
                  FROM records"""
_REPLY_ROWS = "SELECT CAST(group_concat(row) AS BLOB) FROM replies"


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
        """(path, body fingerprint, status, response text) of an earlier request, or None."""
        found = self.db.execute("SELECT row FROM replies WHERE caller = ? AND key = ?", (caller, key)).fetchone()
        if found is None:
            return None
        _caller, _key, path, fingerprint, status, packed = json.loads(found[0])
        return path, fingerprint, status, zlib.decompress(base64.b64decode(packed)).decode("ascii")

    def commit(self, records, reply=None):
        with self._transaction():
            for kind, key, value in records:
                if value is None:
                    self.db.execute("DELETE FROM records WHERE kind = ? AND key = ?", (kind, key))
                else:
                    self.db.execute("INSERT OR REPLACE INTO records VALUES (?, ?, ?)", (kind, key, canonical(value)))
            if reply is not None:
                *head, response = reply
                packed = base64.b64encode(zlib.compress(response.encode("ascii"), 1)).decode("ascii")
                self.db.execute("INSERT INTO replies VALUES (?, ?, ?)", (*head[:2], canonical([*head, packed])))

    def replace(self, records, replies):
        """Swap the whole content; records are (kind, key, value), replies are exported rows."""
        with self._transaction():
            self.db.execute("DELETE FROM records")
            self.db.execute("DELETE FROM replies")
            self.db.executemany(
                "INSERT INTO records VALUES (?, ?, ?)",
                ((kind, key, canonical(value)) for kind, key, value in records),
            )
            self.db.executemany(
                "INSERT INTO replies VALUES (?, ?, ?)", ((row[0], row[1], canonical(row)) for row in replies)
            )

    def snapshot(self):
        """The record rows and reply rows as JSON bytes, as of one moment, without holding up writers."""
        with closing(self._connect()) as db:
            db.execute("BEGIN")
            records = db.execute(_RECORD_ROWS).fetchone()[0] or b""
            replies = db.execute(_REPLY_ROWS).fetchone()[0] or b""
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
