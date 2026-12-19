"""Natural language -> SQL (with one self-repair retry) -> executed result -> explanation."""
import pandas as pd

<<<<<<< HEAD
from modules.query_executor import UnsafeSQLError
from modules.sources.base import DataSource
from utils import llm_client

SQL_SYSTEM = """You are a careful data analyst writing {dialect} SQL.
=======
from modules.query_executor import UnsafeSQLError, execute_sql
from utils import llm_client

SQL_SYSTEM = """You are a careful data analyst writing DuckDB SQL.
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2
Rules:
- Use ONLY the tables and columns in the schema. Never invent columns.
- Write exactly one read-only SELECT statement (CTEs allowed).
- Give aggregated columns clear aliases. Round money/ratios sensibly.
- For "monthly" use date_trunc('month', col). For "top N" use ORDER BY ... DESC LIMIT N.
<<<<<<< HEAD
- For relative time ("last hour", "today") use now(). Do not schema-qualify table names.
- With several tables, join ONLY along the CONFIRMED RELATIONSHIPS in the schema, qualify every column with its table alias, and aggregate to the shared key (CTEs) before combining tables at different grains.
=======
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2
- If the question cannot be answered from the schema, return sql as an empty string and explain in "note".
Return JSON: {"sql": "...", "chart_hint": "bar|line|pie|scatter|histogram|table", "note": "short assumption or limitation"}"""

EXPLAIN_SYSTEM = """You are a data analyst explaining results to a business reader.
Use ONLY the numbers in the result provided. Do not speculate about causes the data cannot show.
Write 2-4 short sentences: the direct answer first, then one notable pattern. If the result is truncated or empty, say so."""


<<<<<<< HEAD
def _gen(question: str, schema: str, dialect: str, previous_sql: str = "", error: str = "") -> dict:
    user = f"SCHEMA:\n{schema}\n\nQUESTION: {question}"
    if error:
        user += f"\n\nYour previous SQL failed.\nSQL: {previous_sql}\nERROR: {error}\nFix it."
    return llm_client.chat_json(SQL_SYSTEM.replace("{dialect}", dialect), user)


def run_analysis(question: str, source: DataSource) -> dict:
    """Returns {sql, df, chart_hint, note, attempts, error}."""
    out = {"sql": "", "df": None, "chart_hint": "table", "note": "", "attempts": 0, "error": None,
           "warnings": [], "lineage": []}
    schema = source.schema_prompt()
    plan = _gen(question, schema, source.dialect)
=======
def _gen(question: str, schema: str, previous_sql: str = "", error: str = "") -> dict:
    user = f"SCHEMA:\n{schema}\n\nQUESTION: {question}"
    if error:
        user += f"\n\nYour previous SQL failed.\nSQL: {previous_sql}\nERROR: {error}\nFix it."
    return llm_client.chat_json(SQL_SYSTEM, user)


def run_analysis(question: str, tables: dict[str, pd.DataFrame], schema: str) -> dict:
    """Returns {sql, df, chart_hint, note, attempts, error}."""
    out = {"sql": "", "df": None, "chart_hint": "table", "note": "", "attempts": 0, "error": None}
    plan = _gen(question, schema)
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2
    for attempt in (1, 2):
        out.update(sql=plan.get("sql", ""), chart_hint=plan.get("chart_hint", "table"),
                   note=plan.get("note", ""), attempts=attempt)
        if not out["sql"]:
            return out  # model says the question can't be answered from this data
        try:
<<<<<<< HEAD
            out["df"], out["error"] = source.run_sql(out["sql"]), None
            out["warnings"], out["lineage"] = list(source.last_warnings), list(source.last_lineage)
=======
            out["df"], out["error"] = execute_sql(out["sql"], tables), None
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2
            return out
        except UnsafeSQLError as e:
            out["error"] = f"Blocked: {e}"
        except Exception as e:  # DuckDB binder/runtime errors
            out["error"] = str(e)
        if attempt == 1:
<<<<<<< HEAD
            plan = _gen(question, schema, source.dialect, out["sql"], out["error"])
=======
            plan = _gen(question, schema, out["sql"], out["error"])
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2
    return out


def explain_result(question: str, sql: str, df: pd.DataFrame, max_rows: int = 30) -> str:
    if df is None or df.empty:
        return "The query returned no rows."
    note = f"(showing first {max_rows} of {len(df)} rows)\n" if len(df) > max_rows else ""
    user = f"QUESTION: {question}\nSQL: {sql}\nRESULT {note}:\n{df.head(max_rows).to_csv(index=False)}"
    return llm_client.chat_text(EXPLAIN_SYSTEM, user)
