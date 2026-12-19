"""Persistent workspaces (sessions): SQLite for metadata, one Parquet file per table.

Every method takes an `owner`, so adding user login later only means passing the real user id.
A session belongs to exactly one owner and other owners get PermissionError.
"""
import json
import os
import re
import shutil
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from modules.data_loader import to_snake
from modules.relationships import Relationship

MAX_TABLES_PER_SESSION = 50
_ID_RE = re.compile(r"^[0-9a-f]{32}$")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, name TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, relationships TEXT);
CREATE TABLE IF NOT EXISTS session_tables (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    name TEXT NOT NULL, rows INTEGER, cols INTEGER, bytes INTEGER,
    source_file TEXT, added_at TEXT NOT NULL, PRIMARY KEY (session_id, name));
"""


@dataclass
class SessionInfo:
    id: str
    name: str
    owner: str
    created_at: str
    updated_at: str
    n_tables: int


@dataclass
class TableMeta:
    name: str
    rows: int
    cols: int
    bytes: int
    source_file: str
    added_at: str
    mtime: int   # file modification time: used as a cache-busting version


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class WorkspaceStore:
    def __init__(self, root: str | os.PathLike = "workspaces"):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._db = self.root / "workspaces.db"
        with self._conn() as c:
            c.executescript(_SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self._db, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---------- helpers ----------
    def _require(self, conn, sid: str, owner: str):
        if not _ID_RE.match(str(sid)):
            raise KeyError("Invalid session id")
        row = conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
        if row is None:
            raise KeyError("Session not found")
        if row["owner"] != owner:
            raise PermissionError("Session belongs to another user")
        return row

    @staticmethod
    def _touch(conn, sid: str):
        conn.execute("UPDATE sessions SET updated_at=? WHERE id=?", (_now(), sid))

    @staticmethod
    def _safe_table_name(name: str) -> str:
        return to_snake(name)[:100]

    def table_path(self, sid: str, name: str) -> Path:
        if not _ID_RE.match(sid):
            raise KeyError("Invalid session id")
        return self.root / sid / f"{self._safe_table_name(name)}.parquet"

    # ---------- sessions ----------
    def create_session(self, name: str, owner: str = "local") -> str:
        name = (name or "").strip() or "New session"
        with self._conn() as c:
            taken = {r["name"] for r in c.execute("SELECT name FROM sessions WHERE owner=?", (owner,))}
            base, n = name, 2
            while name in taken:
                name, n = f"{base} ({n})", n + 1
            sid, now = uuid.uuid4().hex, _now()
            c.execute("INSERT INTO sessions (id, owner, name, created_at, updated_at) VALUES (?,?,?,?,?)",
                      (sid, owner, name, now, now))
        (self.root / sid).mkdir(exist_ok=True)
        return sid

    def list_sessions(self, owner: str = "local") -> list[SessionInfo]:
        with self._conn() as c:
            rows = c.execute("""SELECT s.*, (SELECT COUNT(*) FROM session_tables t WHERE t.session_id = s.id) AS n
                                FROM sessions s WHERE owner=? ORDER BY s.rowid""", (owner,)).fetchall()
        return [SessionInfo(r["id"], r["name"], r["owner"], r["created_at"], r["updated_at"], r["n"]) for r in rows]

    def rename_session(self, sid: str, new_name: str, owner: str = "local") -> None:
        new_name = (new_name or "").strip()
        if not new_name:
            raise ValueError("Name cannot be empty")
        with self._conn() as c:
            self._require(c, sid, owner)
            clash = c.execute("SELECT 1 FROM sessions WHERE owner=? AND name=? AND id<>?", (owner, new_name, sid)).fetchone()
            if clash:
                raise ValueError("You already have a session with that name")
            c.execute("UPDATE sessions SET name=?, updated_at=? WHERE id=?", (new_name, _now(), sid))

    def delete_session(self, sid: str, owner: str = "local") -> None:
        with self._conn() as c:
            self._require(c, sid, owner)
            c.execute("DELETE FROM sessions WHERE id=?", (sid,))
        shutil.rmtree(self.root / sid, ignore_errors=True)

    # ---------- tables ----------
    def has_table(self, sid: str, name: str, owner: str = "local") -> bool:
        with self._conn() as c:
            self._require(c, sid, owner)
            return c.execute("SELECT 1 FROM session_tables WHERE session_id=? AND name=?",
                             (sid, self._safe_table_name(name))).fetchone() is not None

    def add_table(self, sid: str, name: str, df: pd.DataFrame, source_file: str = "", owner: str = "local") -> str:
        """Save (or replace) a table. Returns the stored table name."""
        name = self._safe_table_name(name)
        with self._conn() as c:
            self._require(c, sid, owner)
            exists = c.execute("SELECT 1 FROM session_tables WHERE session_id=? AND name=?", (sid, name)).fetchone()
            count = c.execute("SELECT COUNT(*) FROM session_tables WHERE session_id=?", (sid,)).fetchone()[0]
            if not exists and count >= MAX_TABLES_PER_SESSION:
                raise ValueError(f"A session can hold at most {MAX_TABLES_PER_SESSION} tables")
            path = self.table_path(sid, name)
            path.parent.mkdir(exist_ok=True)
            self._write_parquet(df, path)
            c.execute("""INSERT INTO session_tables (session_id, name, rows, cols, bytes, source_file, added_at)
                         VALUES (?,?,?,?,?,?,?)
                         ON CONFLICT(session_id, name) DO UPDATE SET rows=excluded.rows, cols=excluded.cols,
                         bytes=excluded.bytes, source_file=excluded.source_file, added_at=excluded.added_at""",
                      (sid, name, len(df), df.shape[1], path.stat().st_size, source_file, _now()))
            self._touch(c, sid)
        return name

    @staticmethod
    def _write_parquet(df: pd.DataFrame, path: Path) -> None:
        import pyarrow as pa
        tmp = path.with_suffix(".tmp")
        try:
            df.to_parquet(tmp, index=False)
        except (pa.ArrowInvalid, pa.ArrowTypeError, pa.ArrowNotImplementedError):
            df = df.copy()   # mixed-type columns (e.g. numbers and text): store them as text
            for col in df.columns:
                if not (pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_datetime64_any_dtype(df[col])
                        or pd.api.types.is_bool_dtype(df[col])):
                    df[col] = df[col].astype("string")
            df.to_parquet(tmp, index=False)
        os.replace(tmp, path)   # atomic: readers never see a half-written file

    def remove_table(self, sid: str, name: str, owner: str = "local") -> None:
        name = self._safe_table_name(name)
        with self._conn() as c:
            self._require(c, sid, owner)
            c.execute("DELETE FROM session_tables WHERE session_id=? AND name=?", (sid, name))
            self._touch(c, sid)
        self.table_path(sid, name).unlink(missing_ok=True)

    def list_tables(self, sid: str, owner: str = "local") -> list[TableMeta]:
        with self._conn() as c:
            self._require(c, sid, owner)
            rows = c.execute("SELECT * FROM session_tables WHERE session_id=? ORDER BY added_at, name", (sid,)).fetchall()
        out = []
        for r in rows:
            p = self.table_path(sid, r["name"])
            if p.exists():   # skip rows whose file vanished instead of crashing
                out.append(TableMeta(r["name"], r["rows"], r["cols"], r["bytes"], r["source_file"] or "",
                                     r["added_at"], p.stat().st_mtime_ns))
        return out

    def load_tables(self, sid: str, owner: str = "local") -> dict[str, pd.DataFrame]:
        return {m.name: pd.read_parquet(self.table_path(sid, m.name)) for m in self.list_tables(sid, owner)}

    # ---------- relationships ----------
    def save_relationships(self, sid: str, rels: list[Relationship], owner: str = "local") -> None:
        with self._conn() as c:
            self._require(c, sid, owner)
            c.execute("UPDATE sessions SET relationships=? WHERE id=?", (json.dumps([asdict(r) for r in rels]), sid))

    def load_relationships(self, sid: str, owner: str = "local") -> list[Relationship] | None:
        with self._conn() as c:
            raw = self._require(c, sid, owner)["relationships"]
        return None if raw is None else [Relationship(**d) for d in json.loads(raw)]


def merge_relationships(old: list[Relationship], new: list[Relationship]) -> list[Relationship]:
    """Keep the user's earlier tick/untick choices for links that still exist after the tables changed."""
    previous = {r.endpoints(): r for r in old}
    for r in new:
        o = previous.get(r.endpoints())
        if o and r.cardinality != "many_to_many" and o.status in ("confirmed", "rejected"):
            r.status = o.status
    return new
