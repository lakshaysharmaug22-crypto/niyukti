"""The gate's own records: levels, proposals, actions, and a log that shows if anyone edits it."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS levels (
  agent TEXT, company TEXT, task TEXT, level INTEGER NOT NULL, PRIMARY KEY (agent, company, task));
CREATE TABLE IF NOT EXISTS proposals (
  id TEXT PRIMARY KEY, agent TEXT, company TEXT, case_id TEXT, task TEXT, tool TEXT, args TEXT, change TEXT,
  status TEXT NOT NULL, made_at REAL, reviewer TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS actions (
  case_id TEXT, company TEXT, key TEXT UNIQUE, tool TEXT, args TEXT, status TEXT NOT NULL, result TEXT,
  PRIMARY KEY (company, case_id));
CREATE TABLE IF NOT EXISTS log (n INTEGER PRIMARY KEY, at REAL, who TEXT, event TEXT, body TEXT, prev TEXT, hash TEXT);
CREATE TRIGGER IF NOT EXISTS log_no_update BEFORE UPDATE ON log BEGIN SELECT RAISE(ABORT, 'the log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS log_no_delete BEFORE DELETE ON log BEGIN SELECT RAISE(ABORT, 'the log is append-only'); END;
"""


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(*parts: Any) -> str:
    return hashlib.sha256("\x1f".join(p if isinstance(p, str) else canonical(p) for p in parts).encode()).hexdigest()


class Store:
    def __init__(self, path: Path | str) -> None:
        self.con = sqlite3.connect(path, isolation_level=None, check_same_thread=False, timeout=10)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(SCHEMA)

    @contextmanager
    def locked(self) -> Iterator[sqlite3.Connection]:
        """One writer at a time, across threads and processes that share the file."""
        self.con.execute("BEGIN IMMEDIATE")
        try:
            yield self.con
        except BaseException:
            self.con.execute("ROLLBACK")
            raise
        self.con.execute("COMMIT")

    def log(self, at: float, who: str, event: str, body: dict[str, Any]) -> None:
        last = self.con.execute("SELECT n, hash FROM log ORDER BY n DESC LIMIT 1").fetchone()
        n, prev = (last["n"] + 1, last["hash"]) if last else (1, "")
        text = canonical(body)
        row = (n, at, who, event, text, prev, digest(prev, str(n), repr(at), who, event, text))
        self.con.execute("INSERT INTO log VALUES (?,?,?,?,?,?,?)", row)

    def entries(self) -> list[dict[str, Any]]:
        rows = self.con.execute("SELECT * FROM log ORDER BY n").fetchall()
        return [{**dict(r), "body": json.loads(r["body"])} for r in rows]

    def broken_at(self) -> int | None:
        """The first log entry that was changed or removed, or None if the chain holds."""
        prev = ""
        for i, r in enumerate(self.con.execute("SELECT * FROM log ORDER BY n"), 1):
            want = digest(prev, str(r["n"]), repr(r["at"]), r["who"], r["event"], r["body"])
            if r["n"] != i or r["prev"] != prev or r["hash"] != want:
                return i
            prev = r["hash"]
        return None

    def close(self) -> None:
        self.con.close()
