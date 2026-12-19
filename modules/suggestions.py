"""Starter questions built from column roles and confirmed relationships (no LLM, no hardcoded names)."""
import pandas as pd

from modules.data_understanding import infer_column_roles
from modules.relationships import Relationship


def _roles(df: pd.DataFrame) -> dict[str, list[str]]:
    r = infer_column_roles(df)
    return {k: [c for c, role in r.items() if role == k] for k in ("numeric", "categorical", "datetime")}


def suggest_questions(tables: dict[str, pd.DataFrame], rels: list[Relationship] | None = None,
                      limit: int = 3) -> list[str]:
    """Most interesting first: cross-table totals, trends, averages; plain counts only to fill up."""
    roles = {name: _roles(df) for name, df in tables.items()}
    rich: list[str] = []
    basic: list[str] = []

    for r in rels or []:                                   # a measure in the child table by a label in the parent table
        if r.status == "confirmed" and r.cardinality == "one_to_many":
            nums, cats = roles[r.child_table]["numeric"], roles[r.parent_table]["categorical"]
            if nums and cats:
                rich.append(f"Total {nums[0]} by {cats[0]}")

    for name, ro in roles.items():
        if ro["numeric"] and ro["datetime"]:
            rich.append(f"Monthly trend of {ro['numeric'][0]}")
        if ro["numeric"] and ro["categorical"]:
            rich.append(f"Average {ro['numeric'][0]} by {ro['categorical'][0]}")
        if ro["categorical"]:
            basic.append(f"Count of {name} by {ro['categorical'][0]}")

    out = list(dict.fromkeys(rich + basic))                # de-duplicate, keep order
    if not out:
        out = [f"How many rows are in {n}?" for n in tables]
    return out[:limit]
