import io
import numpy as np
import pandas as pd
import pytest

from modules.data_loader import load_file
from modules.data_profiler import overview, column_table
from modules.data_understanding import infer_column_roles
from modules.query_executor import UnsafeSQLError, execute_sql, validate_sql
from modules.visualization import build_chart


def make_df(n=200):
    rng = np.random.default_rng(0)
    return pd.DataFrame({
        "Order ID": range(n),
        "Order Date": pd.date_range("2024-01-01", periods=n).astype(str),
        "Category": rng.choice(["A", "B", "C"], n),
        "Revenue ($)": rng.normal(100, 20, n).round(2),
    })


def to_file(df, name="Sales Data.csv"):
    buf = io.BytesIO(df.to_csv(index=False).encode())
    buf.name = name
    return buf


@pytest.fixture
def tables():
    return load_file(to_file(make_df()))


def test_loader_normalizes_and_parses_dates(tables):
    df = tables["sales_data"]
    assert list(df.columns) == ["order_id", "order_date", "category", "revenue"]
    assert str(df["order_date"].dtype).startswith("datetime")


def test_profile_and_roles(tables):
    df = tables["sales_data"]
    assert overview(df)["rows"] == 200
    assert len(column_table(df)) == 4
    roles = infer_column_roles(df)
    assert roles["order_id"] == "id" and roles["order_date"] == "datetime"
    assert roles["category"] == "categorical" and roles["revenue"] == "numeric"


def test_valid_query_runs(tables):
    out = execute_sql("SELECT category, SUM(revenue) AS total FROM sales_data GROUP BY 1", tables)
    assert set(out["category"]) == {"A", "B", "C"}
    assert build_chart(out, "bar") is not None


def test_cte_and_monthly(tables):
    sql = "WITH m AS (SELECT date_trunc('month', order_date) AS month, SUM(revenue) r FROM sales_data GROUP BY 1) SELECT * FROM m ORDER BY 1"
    assert len(execute_sql(sql, tables)) >= 6


@pytest.mark.parametrize("sql", [
    "DROP TABLE sales_data",
    "DELETE FROM sales_data",
    "SELECT 1; DROP TABLE sales_data",
    "SELECT * FROM other_table",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM '/etc/passwd'",
    "COPY sales_data TO '/tmp/x.csv'",
    "PRAGMA database_list",
    "INSERT INTO sales_data VALUES (1,2,3,4)",
])
def test_unsafe_sql_blocked(sql, tables):
    with pytest.raises(UnsafeSQLError):
        validate_sql(sql, set(tables))
