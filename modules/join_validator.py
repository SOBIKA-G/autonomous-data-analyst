"""Verify that joins in LLM-written SQL follow confirmed relationships and are safe from row multiplication."""
from dataclasses import dataclass, field

import pandas as pd
import sqlglot
from sqlglot import exp

from modules.query_executor import UnsafeSQLError
from modules.relationships import Relationship


class JoinValidationError(UnsafeSQLError):
    pass


@dataclass
class JoinReport:
    used: list[Relationship] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    tables: list[str] = field(default_factory=list)


def _confirmed_text(rels) -> str:
    ok = [r.label() for r in rels or [] if r.status == "confirmed"]
    return "; ".join(ok) if ok else "none"


def _alias_map(tree, table_cols: dict) -> dict:
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    amap: dict = {}
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if name in ctes or name not in table_cols:
            continue
        alias = (t.alias or t.name).lower()
        amap[alias] = None if amap.get(alias, name) != name else name  # ambiguous alias -> None
    return amap


def _resolve(col: exp.Column, amap: dict, table_cols: dict):
    """Base table a column belongs to, or None if derived/ambiguous."""
    q = col.table.lower()
    if q:
        return amap.get(q)
    present = {t for t in set(amap.values()) if t and col.name.lower() in table_cols[t]}
    return next(iter(present)) if len(present) == 1 else None


def validate_joins(sql: str, tables: dict[str, pd.DataFrame], relationships: list[Relationship] | None) -> JoinReport:
    tree = sqlglot.parse_one(sql, read="duckdb")
    table_cols = {t.lower(): {c.lower() for c in df.columns} for t, df in tables.items()}
    amap = _alias_map(tree, table_cols)
    in_query = sorted({v for v in amap.values() if v})
    report = JoinReport(tables=in_query)
    joins = list(tree.find_all(exp.Join))
    if not joins:
        return report

    index = {r.endpoints(): r for r in relationships or []}
    hint = f" Confirmed relationships: {_confirmed_text(relationships)}."
    used: dict[str, Relationship] = {}
    warnings: dict[str, None] = {}

    def check_pair(lt, lc, rt, rc):
        rel = index.get(frozenset({(lt, lc), (rt, rc)}))
        if rel is None:
            raise JoinValidationError(f"Join {lt}.{lc} = {rt}.{rc} is not a known relationship.{hint}")
        if rel.cardinality == "many_to_many":
            raise JoinValidationError(
                f"Joining {rel.label()} directly is many-to-many and would multiply rows. "
                "Aggregate each side to one row per key in a CTE first, or join through the parent table.")
        if rel.status != "confirmed":
            raise JoinValidationError(f"Relationship {rel.label()} is not confirmed.{hint}")
        used[rel.label()] = rel

    for j in joins:
        if j.args.get("method") == "NATURAL":
            raise JoinValidationError("NATURAL JOIN is not allowed; join explicitly on confirmed keys.")
        right = j.this
        right_table = amap.get((right.alias or right.name).lower()) if isinstance(right, exp.Table) else None
        on, using = j.args.get("on"), j.args.get("using")

        if not on and not using:
            if right_table and len(in_query) >= 2:
                raise JoinValidationError("Cross join / join without a condition is not allowed.")
            warnings["A join without a condition involving a subquery could not be verified."] = None
            continue

        if using:
            for ident in using:
                col = getattr(ident, "name", str(ident)).lower()
                others = [t for t in in_query if t != right_table and col in table_cols[t]]
                if right_table is None or not others:
                    warnings["A USING join involving a subquery could not be verified."] = None
                    continue
                if not any(frozenset({(right_table, col), (o, col)}) in index for o in others):
                    raise JoinValidationError(f"USING ({col}) joins {right_table} on a non-relationship.{hint}")
                for o in others:
                    if frozenset({(right_table, col), (o, col)}) in index:
                        check_pair(right_table, col, o, col)
            continue

        checked = False
        for eq in on.find_all(exp.EQ):
            if not (isinstance(eq.left, exp.Column) and isinstance(eq.right, exp.Column)):
                continue
            lt, rt = _resolve(eq.left, amap, table_cols), _resolve(eq.right, amap, table_cols)
            if lt is None or rt is None:
                warnings["A join involving a subquery/CTE could not be verified against confirmed relationships."] = None
                checked = True
            elif lt == rt:
                checked = True  # self-join, not validated
            else:
                check_pair(lt, eq.left.name.lower(), rt, eq.right.name.lower())
                checked = True
        if not checked and right_table:
            raise JoinValidationError("Join condition must equate key columns of a confirmed relationship." + hint)

    # fan-out: aggregating a parent-table column while its child table is joined in repeats the parent's values
    for agg in tree.find_all(exp.Sum, exp.Avg, exp.Count):
        if isinstance(agg.this, exp.Distinct):
            continue
        for col in agg.find_all(exp.Column):
            t = _resolve(col, amap, table_cols)
            for r in used.values():
                if r.cardinality == "one_to_many" and t == r.parent_table and r.child_table in in_query:
                    warnings[f"{agg.key.upper()} over {t}.{col.name} after joining {r.child_table}: values may be counted "
                             f"once per {r.child_table} row. Aggregate {r.child_table} first, or use COUNT(DISTINCT ...)."] = None

    for r in used.values():
        if r.orphan_rows:
            warnings[f"{r.orphan_rows} of {r.child_rows} {r.child_table}.{r.child_col} values have no match in "
                     f"{r.parent_table}; inner joins drop those rows."] = None

    report.used, report.warnings = list(used.values()), list(warnings)
    return report
