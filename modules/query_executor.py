"""Validate LLM-generated SQL and run it safely on in-memory DuckDB."""
import threading

import duckdb
import pandas as pd
import sqlglot
from sqlglot import exp

FORBIDDEN = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
             exp.Command, exp.Copy, exp.Set, exp.Pragma, exp.Attach, exp.Use,
             exp.TruncateTable, exp.Merge, exp.Transaction)
BLOCKED_FUNCS = ("read_", "glob", "copy", "export", "load", "install", "pragma", "duckdb_", "sniff_")


class UnsafeSQLError(ValueError):
    pass


def validate_sql(sql: str, allowed_tables: set[str]) -> str:
    """Return cleaned SQL or raise UnsafeSQLError. Read-only, single statement, known tables only."""
    sql = sql.strip().rstrip(";")
    try:
        statements = sqlglot.parse(sql, read="duckdb")
    except sqlglot.errors.ParseError as e:
        raise UnsafeSQLError(f"SQL could not be parsed: {e}")
    if len(statements) != 1 or statements[0] is None:
        raise UnsafeSQLError("Exactly one SQL statement is allowed.")
    tree = statements[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Subquery)):
        raise UnsafeSQLError("Only SELECT queries are allowed.")
    if tree.find(*FORBIDDEN):
        raise UnsafeSQLError("Query contains a forbidden operation.")

    for fn in tree.find_all(exp.Func):
        name = (fn.name or fn.sql_name() or "").lower()
        if name.startswith(BLOCKED_FUNCS):
            raise UnsafeSQLError(f"Function not allowed: {name}")

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    allowed = {t.lower() for t in allowed_tables} | cte_names
    for t in tree.find_all(exp.Table):
        if not isinstance(t.this, exp.Identifier):
            raise UnsafeSQLError("Table functions are not allowed.")
        if t.name.lower() not in allowed:
            raise UnsafeSQLError(f"Unknown table: {t.name}")
    return sql


def execute_sql(sql: str, tables: dict[str, pd.DataFrame], max_rows: int = 5000,
                timeout_s: float = 20.0) -> pd.DataFrame:
    sql = validate_sql(sql, set(tables))
    con = duckdb.connect(":memory:")
    try:
        for name, df in tables.items():
            con.register(name, df)
        con.execute("SET enable_external_access=false")
        timer = threading.Timer(timeout_s, con.interrupt)
        timer.start()
        try:
            return con.execute(f"SELECT * FROM ({sql}) AS q LIMIT {int(max_rows)}").df()
        finally:
            timer.cancel()
    finally:
        con.close()
