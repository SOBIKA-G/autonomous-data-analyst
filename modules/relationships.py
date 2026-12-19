"""Detect likely table relationships from the data itself (not from LLM guesses).

A relationship is  child.column -> parent.column  where the parent column is a unique key
and (almost) every child value exists in it. Evidence = value overlap + name similarity.
"""
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

import pandas as pd

GENERIC = {"id", "index", "key", "code", "name", "date", "type", "status", "value", "count", "number"}
KEYLIKE = re.compile(r"(_id|_key|_uuid|_no|_number)$")
SAMPLE = 5000          # max distinct child values compared per candidate pair
MIN_COVERAGE = 0.8     # share of child values that must exist in the parent key
AUTO_CONFIRM = 0.9     # confidence at/above which a relationship is pre-accepted


@dataclass
class Relationship:
    child_table: str
    child_col: str
    parent_table: str
    parent_col: str
    cardinality: str        # one_to_many | one_to_one | many_to_many
    coverage: float         # share of distinct child values found in parent
    orphan_rows: int        # child rows with no parent
    child_rows: int
    confidence: float
    status: str = "proposed"   # proposed | confirmed | rejected | blocked

    def endpoints(self) -> frozenset:
        return frozenset({(self.child_table, self.child_col), (self.parent_table, self.parent_col)})

    def label(self) -> str:
        return f"{self.child_table}.{self.child_col} = {self.parent_table}.{self.parent_col}"

    def describe(self) -> str:
        return {"one_to_many": f"many {self.child_table} rows per {self.parent_table} row",
                "one_to_one": "one-to-one",
                "many_to_many": "many-to-many (joining directly multiplies rows)"}[self.cardinality]


def _singular(s: str) -> str:
    s = s.lower()
    if s.endswith("ies"):
        return s[:-3] + "y"
    return s[:-1] if s.endswith("s") else s


def _name_score(child_table, child_col, parent_table, parent_col) -> float:
    if child_col == parent_col and child_col not in GENERIC:
        return 1.0
    p = _singular(parent_table)
    if child_col in {f"{p}_{parent_col}", f"{p}_id", f"{p}id", f"{p}_key"} and (
            parent_col in GENERIC or child_col == f"{p}_{parent_col}"):
        return 0.8
    if (child_col not in GENERIC and parent_col not in GENERIC
            and SequenceMatcher(None, child_col, parent_col).ratio() >= 0.8):
        return 0.4
    return 0.0


def _normalize(s: pd.Series):
    """Comparable string form of a column's non-null values, or None if it can't be a key."""
    if pd.api.types.is_bool_dtype(s) or pd.api.types.is_datetime64_any_dtype(s):
        return None
    s = s.dropna()
    if pd.api.types.is_float_dtype(s):
        if len(s) and not (s % 1 == 0).all():
            return None
        s = s.astype("int64")
    return s.astype(str).str.strip()


def _profile(tables: dict[str, pd.DataFrame]) -> dict:
    info = {}
    for t, df in tables.items():
        for c in df.columns:
            norm = _normalize(df[c])
            if norm is None or len(norm) == 0:
                continue
            is_str = not pd.api.types.is_numeric_dtype(df[c])
            if is_str and norm.str.len().mean() > 64:
                continue  # free text, never a key
            nun = norm.nunique()
            info[(t, c)] = {"norm": norm, "nunique": nun, "rows": len(df), "nonnull": len(norm),
                            "unique_vals": nun == len(norm), "no_nulls": len(norm) == len(df),
                            "is_str": is_str}
    return info


def _distinct_sample(norm: pd.Series) -> pd.Series:
    d = norm.drop_duplicates()
    return d.sample(SAMPLE, random_state=0) if len(d) > SAMPLE else d


def detect_relationships(tables: dict[str, pd.DataFrame]) -> list[Relationship]:
    info = _profile(tables)
    found: dict[frozenset, Relationship] = {}

    # parent keys: unique, no nulls
    for (pt, pc), p in info.items():
        if not (p["unique_vals"] and p["no_nulls"] and p["nunique"] >= 2):
            continue
        pset = None
        for (ct, cc), c in info.items():
            if ct == pt or c["nunique"] < 2:
                continue
            ns = _name_score(ct, cc, pt, pc)
            # name-free matches only for string keys (random overlap of text IDs is very unlikely)
            name_free = ns == 0 and p["is_str"] and c["is_str"] and p["nunique"] >= 10 and c["nunique"] >= 10
            if ns == 0 and not name_free:
                continue
            pset = pset or set(p["norm"])
            cov = float(_distinct_sample(c["norm"]).isin(pset).mean())
            if cov < MIN_COVERAGE:
                continue
            conf = round(0.6 * cov + 0.4 * (ns if ns > 0 else 0.6), 3)
            rel = Relationship(
                child_table=ct, child_col=cc, parent_table=pt, parent_col=pc,
                cardinality="one_to_one" if c["unique_vals"] else "one_to_many",
                coverage=round(cov, 4), orphan_rows=int((~c["norm"].isin(pset)).sum()),
                child_rows=c["nonnull"], confidence=conf,
                status="confirmed" if conf >= AUTO_CONFIRM else "proposed")
            key = rel.endpoints()
            best = found.get(key)
            if best is None or (rel.coverage, p["rows"]) > (best.coverage, info[(best.parent_table, best.parent_col)]["rows"]):
                found[key] = rel

    # many-to-many: same key-like column in two tables, unique in neither -> joining multiplies rows
    keys = [k for k, v in info.items() if not v["unique_vals"] and KEYLIKE.search(k[1])]
    for i, (t1, c1) in enumerate(keys):
        for (t2, c2) in keys[i + 1:]:
            if t1 == t2 or c1 != c2 or frozenset({(t1, c1), (t2, c2)}) in found:
                continue
            a, b = info[(t1, c1)], info[(t2, c2)]
            ca = float(_distinct_sample(a["norm"]).isin(set(b["norm"])).mean())
            cb = float(_distinct_sample(b["norm"]).isin(set(a["norm"])).mean())
            if min(ca, cb) >= MIN_COVERAGE:
                rel = Relationship(t1, c1, t2, c2, "many_to_many", round(min(ca, cb), 4), 0, a["nonnull"], 0.5, "blocked")
                found[rel.endpoints()] = rel

    return sorted(found.values(), key=lambda r: (-r.confidence, r.label()))


def relationships_prompt(rels: list[Relationship] | None, n_tables: int) -> str:
    """Text appended to the schema so the LLM only joins along confirmed links."""
    if n_tables < 2:
        return ""
    ok = [r for r in rels or [] if r.status == "confirmed"]
    lines = []
    if ok:
        lines.append("CONFIRMED RELATIONSHIPS (join ONLY along these; qualify every column with its table alias):")
        lines += [f"  - {r.label()}  [{r.describe()}]" for r in ok]
    else:
        lines.append("There are NO confirmed relationships between tables: do not join tables.")
    blocked = [r for r in rels or [] if r.cardinality == "many_to_many"]
    if blocked:
        lines.append("NEVER join these directly (many-to-many, rows multiply). Aggregate one side per key in a CTE first, "
                     "or go through a parent table:")
        lines += [f"  - {r.label()}" for r in blocked]
    lines.append("JOIN SAFETY: when combining tables at different grains, aggregate each to the shared key first (CTEs) "
                 "and join the aggregates. Never SUM/AVG/COUNT a parent-table column after joining it to its child table.")
    return "\n".join(lines)
