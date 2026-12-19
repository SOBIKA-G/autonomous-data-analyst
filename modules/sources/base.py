"""The only interface the analyst depends on. Add new backends by subclassing DataSource."""
from abc import ABC, abstractmethod
from datetime import datetime

import pandas as pd


class DataSource(ABC):
    name: str = "source"
    dialect: str = "duckdb"          # SQL dialect the LLM should write and the validator should parse
    # Set by run_sql() on sources that validate joins. Class-level defaults so subclasses need no super().__init__().
    last_warnings: tuple = ()        # join / data-quality warnings for the last query
    last_lineage: tuple = ()         # tables and relationships used by the last query

    @abstractmethod
    def tables(self) -> list[str]:
        """Names of queryable tables."""

    @abstractmethod
    def schema_prompt(self) -> str:
        """Compact schema description given to the LLM (metadata and small samples only)."""

    @abstractmethod
    def sample(self, table: str, n: int = 50_000) -> pd.DataFrame:
        """Up to n rows of a table, used for profiling and previews."""

    @abstractmethod
    def run_sql(self, sql: str, max_rows: int = 5000, timeout_s: float = 20.0) -> pd.DataFrame:
        """Validate and execute a read-only SELECT. Must raise on unsafe SQL."""

    def last_updated(self) -> datetime | None:
        """When the data was last refreshed. Streaming sources override this (freshness)."""
        return None
