"""Dataset-agnostic profiling. Nothing here knows about specific column names."""
import pandas as pd


def overview(df: pd.DataFrame) -> dict:
    return {
        "rows": len(df),
        "columns": df.shape[1],
        "duplicate_rows": int(df.duplicated().sum()),
        "memory_mb": round(df.memory_usage(deep=True).sum() / 1e6, 2),
        "total_missing_cells": int(df.isna().sum().sum()),
    }


def column_table(df: pd.DataFrame) -> pd.DataFrame:
    n = max(len(df), 1)
    return pd.DataFrame({
        "column": df.columns,
        "dtype": [str(t) for t in df.dtypes],
        "missing": df.isna().sum().values,
        "missing_%": (df.isna().sum().values / n * 100).round(2),
        "unique": df.nunique().values,
    })


def numeric_summary(df: pd.DataFrame) -> pd.DataFrame:
    num = df.select_dtypes(include="number")
    return num.describe().T.round(3) if not num.empty else pd.DataFrame()


def categorical_summary(df: pd.DataFrame, top_n: int = 5) -> pd.DataFrame:
    cols = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_datetime64_any_dtype(df[c])]
    rows = []
    for c in cols:
        vc = df[c].value_counts(dropna=True)
        rows.append({
            "column": c,
            "unique": df[c].nunique(),
            "top_values": ", ".join(f"{k} ({v})" for k, v in vc.head(top_n).items()),
        })
    return pd.DataFrame(rows)


def datetime_summary(df: pd.DataFrame) -> pd.DataFrame:
    cols = df.select_dtypes(include="datetime").columns
    return pd.DataFrame({"column": cols,
                         "min": [df[c].min() for c in cols],
                         "max": [df[c].max() for c in cols]}) if len(cols) else pd.DataFrame()
<<<<<<< HEAD


def overview_table(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per table: used for the 'all tables at a glance' view."""
    rows = []
    for name, df in tables.items():
        cells = max(df.shape[0] * df.shape[1], 1)
        missing = int(df.isna().sum().sum())
        rows.append({
            "table": name, "rows": len(df), "columns": df.shape[1],
            "missing cells": missing, "missing %": round(missing / cells * 100, 2),
            "duplicate rows": int(df.duplicated().sum()),
            "memory (MB)": round(df.memory_usage(deep=True).sum() / 1e6, 2),
        })
    return pd.DataFrame(rows)
=======
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2
