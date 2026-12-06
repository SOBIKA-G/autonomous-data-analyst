"""Infer column roles and build the schema text that is given to the LLM."""
import pandas as pd


def infer_column_roles(df: pd.DataFrame) -> dict[str, str]:
    roles, n = {}, max(len(df), 1)
    for col in df.columns:
        s, nun = df[col], df[col].nunique()
        if pd.api.types.is_datetime64_any_dtype(s):
            roles[col] = "datetime"
        elif pd.api.types.is_bool_dtype(s):
            roles[col] = "boolean"
        elif col.endswith("_id") or col == "id" or (nun / n > 0.95 and nun > 20 and not pd.api.types.is_float_dtype(s)):
            roles[col] = "id"
        elif pd.api.types.is_numeric_dtype(s):
            roles[col] = "categorical" if nun <= 10 and pd.api.types.is_integer_dtype(s) else "numeric"
        else:
            avg_len = s.dropna().astype(str).str.len().mean() if s.notna().any() else 0
            roles[col] = "text" if avg_len > 60 else "categorical"
    return roles


def describe_column(df: pd.DataFrame, col: str, role: str) -> str:
    s = df[col]
    if role == "numeric":
        return f"min={s.min():.4g}, max={s.max():.4g}, mean={s.mean():.4g}"
    if role == "datetime":
        return f"range {s.min()} to {s.max()}"
    if role == "categorical":
        vals = s.dropna().value_counts().head(8).index.tolist()
        return f"{s.nunique()} distinct, e.g. {vals}"
    ex = s.dropna().astype(str).head(2).tolist()
    return f"e.g. {ex}"


def build_schema_prompt(tables: dict[str, pd.DataFrame]) -> str:
    """Compact, deterministic schema description (only metadata and a few examples, not full data)."""
    parts = []
    for name, df in tables.items():
        roles = infer_column_roles(df)
        lines = [f"TABLE {name} ({len(df)} rows)"]
        for col in df.columns:
            lines.append(f"  - {col} [{df[col].dtype}, {roles[col]}]: {describe_column(df, col, roles[col])}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)
