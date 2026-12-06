"""Load CSV / Excel files into DataFrames with cleaned column names and parsed dates."""
import re
import warnings

import pandas as pd


def to_snake(name: str) -> str:
    name = re.sub(r"[^0-9a-zA-Z]+", "_", str(name).strip()).strip("_").lower()
    if not name:
        name = "col"
    return f"c_{name}" if name[0].isdigit() else name


def make_unique(names: list[str]) -> list[str]:
    seen, out = {}, []
    for n in names:
        if n in seen:
            seen[n] += 1
            out.append(f"{n}_{seen[n]}")
        else:
            seen[n] = 0
            out.append(n)
    return out


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = make_unique([to_snake(c) for c in df.columns])
    return df


def coerce_dates(df: pd.DataFrame, threshold: float = 0.9) -> pd.DataFrame:
    """Convert text columns to datetime when almost all non-null values parse as dates."""
    df = df.copy()
    for col in df.columns:
        if pd.api.types.is_numeric_dtype(df[col]) or pd.api.types.is_datetime64_any_dtype(df[col]) or pd.api.types.is_bool_dtype(df[col]):
            continue
        sample = df[col].dropna().astype(str).head(500)
        if sample.empty or sample.str.fullmatch(r"-?\d+(\.\d+)?").mean() > 0.5:
            continue  # skip empty and numeric-looking text
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            parsed_sample = pd.to_datetime(sample, errors="coerce")
        if parsed_sample.notna().mean() >= threshold:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                df[col] = pd.to_datetime(df[col], errors="coerce")
    return df


def _read_csv(file) -> pd.DataFrame:
    for enc in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            file.seek(0)
            return pd.read_csv(file, encoding=enc, low_memory=False)
        except UnicodeDecodeError:
            continue
    raise ValueError("Could not decode CSV file.")


def table_name_from(filename: str, suffix: str = "") -> str:
    base = filename.rsplit(".", 1)[0]
    return to_snake(base + (f"_{suffix}" if suffix else ""))


def load_file(file) -> dict[str, pd.DataFrame]:
    """Return {table_name: DataFrame}. Excel workbooks yield one table per sheet."""
    name = file.name.lower()
    if name.endswith(".csv"):
        raw = {table_name_from(file.name): _read_csv(file)}
    elif name.endswith((".xlsx", ".xls")):
        file.seek(0)
        sheets = pd.read_excel(file, sheet_name=None)
        raw = {table_name_from(file.name, s if len(sheets) > 1 else ""): d for s, d in sheets.items()}
    else:
        raise ValueError(f"Unsupported file type: {file.name}")

    return {t: coerce_dates(normalize_columns(df)) for t, df in raw.items() if not df.empty}
