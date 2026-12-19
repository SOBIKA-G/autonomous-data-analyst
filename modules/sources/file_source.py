"""Uploaded CSV/Excel files, queried through in-memory DuckDB, with relationship-aware joins."""
from datetime import datetime

import pandas as pd

from modules.data_understanding import build_schema_prompt
from modules.join_validator import validate_joins
from modules.query_executor import execute_sql, validate_sql
from modules.relationships import Relationship, detect_relationships, relationships_prompt
from modules.sources.base import DataSource


class FileSource(DataSource):
    """relationships=None -> auto-detect (high-confidence ones are pre-confirmed).
    relationships=[...]  -> use exactly this list (shared object, so UI edits take effect immediately)."""

    def __init__(self, tables: dict[str, pd.DataFrame], name: str = "uploaded files",
                 relationships: list[Relationship] | None = None):
        self._tables = tables
        self.name = name
        self._loaded_at = datetime.now()
        self._schema = build_schema_prompt(tables)  # computed once
        self._rels = relationships
        self._rels_auto = relationships is None

    # Lazy so subclasses that replace self._tables (e.g. MongoSource.refresh) still get correct relationships.
    @property
    def relationships(self) -> list[Relationship]:
        sig = tuple((t, len(df), tuple(df.columns)) for t, df in self._tables.items())
        if getattr(self, "_rels", None) is None or (getattr(self, "_rels_auto", True) and getattr(self, "_rels_sig", None) != sig):
            self._rels = detect_relationships(self._tables) if len(self._tables) > 1 else []
            self._rels_auto, self._rels_sig = True, sig
        return self._rels

    def set_relationships(self, relationships: list[Relationship]) -> None:
        """Use exactly this (shared) list; edits made to it elsewhere take effect immediately."""
        self._rels, self._rels_auto = relationships, False

    def tables(self) -> list[str]:
        return list(self._tables)

    def schema_prompt(self) -> str:
        rel = relationships_prompt(self.relationships, len(self._tables)) if len(self._tables) > 1 else ""
        return self._schema + ("\n\n" + rel if rel else "")

    def sample(self, table: str, n: int = 50_000) -> pd.DataFrame:
        return self._tables[table].head(n)

    def run_sql(self, sql: str, max_rows: int = 5000, timeout_s: float = 20.0) -> pd.DataFrame:
        self.last_warnings, self.last_lineage = (), ()
        sql = validate_sql(sql, set(self._tables))
        report = validate_joins(sql, self._tables, self.relationships)
        df = execute_sql(sql, self._tables, max_rows=max_rows, timeout_s=timeout_s)
        self.last_warnings = tuple(report.warnings)
        lineage = []
        if report.tables:
            lineage.append("Tables used: " + ", ".join(report.tables))
        lineage += [f"Joined on {r.label()} ({r.coverage:.1%} match)" for r in report.used]
        self.last_lineage = tuple(lineage)
        return df

    def last_updated(self) -> datetime:
        return self._loaded_at
