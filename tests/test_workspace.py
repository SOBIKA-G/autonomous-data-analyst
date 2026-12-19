import os

import pandas as pd
import pytest

from modules.data_profiler import overview_table
from modules.relationships import detect_relationships
from modules.workspace import MAX_TABLES_PER_SESSION, WorkspaceStore, merge_relationships
from tests.sample_data import olist_like


@pytest.fixture
def store(tmp_path):
    return WorkspaceStore(tmp_path / "ws")


def df_small():
    return pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})


# ---------- sessions ----------
def test_create_list_rename_delete(store):
    s1 = store.create_session("Sales")
    s2 = store.create_session("Sales")          # duplicate names get a suffix
    names = [s.name for s in store.list_sessions()]
    assert names == ["Sales", "Sales (2)"]
    store.rename_session(s1, "Olist")
    assert store.list_sessions()[0].name == "Olist"
    with pytest.raises(ValueError):
        store.rename_session(s1, "Sales (2)")   # clash
    with pytest.raises(ValueError):
        store.rename_session(s1, "   ")
    store.delete_session(s2)
    assert [s.id for s in store.list_sessions()] == [s1]


def test_sessions_listed_in_creation_order_not_alphabetical(store):
    for name in ("Zed", "Alpha", "Mid"):        # created within the same second
        store.create_session(name)
    assert [s.name for s in store.list_sessions()] == ["Zed", "Alpha", "Mid"]


def test_delete_session_removes_files(store):
    sid = store.create_session("x")
    store.add_table(sid, "t", df_small())
    folder = store.root / sid
    assert any(folder.iterdir())
    store.delete_session(sid)
    assert not folder.exists()


def test_owner_isolation(store):
    sid = store.create_session("private", owner="alice")
    store.add_table(sid, "t", df_small(), owner="alice")
    assert store.list_sessions("bob") == []
    for call in (lambda: store.list_tables(sid, "bob"),
                 lambda: store.add_table(sid, "t2", df_small(), owner="bob"),
                 lambda: store.delete_session(sid, "bob"),
                 lambda: store.load_relationships(sid, "bob")):
        with pytest.raises(PermissionError):
            call()


def test_path_traversal_rejected(store):
    with pytest.raises(KeyError):
        store.list_tables("../../etc", "local")


# ---------- tables ----------
def test_add_replace_remove_table(store):
    sid = store.create_session("s")
    assert store.add_table(sid, "Sales Data", df_small(), "sales.csv") == "sales_data"
    meta = store.list_tables(sid)[0]
    assert (meta.name, meta.rows, meta.cols, meta.source_file) == ("sales_data", 3, 2, "sales.csv")
    assert store.has_table(sid, "sales_data")

    store.add_table(sid, "sales_data", pd.DataFrame({"a": range(10)}), "v2.csv")   # replace
    meta = store.list_tables(sid)[0]
    assert meta.rows == 10 and len(store.list_tables(sid)) == 1

    store.remove_table(sid, "sales_data")
    assert store.list_tables(sid) == [] and not store.table_path(sid, "sales_data").exists()


def test_roundtrip_preserves_data(store):
    sid = store.create_session("s")
    t = olist_like()
    for name, df in t.items():
        store.add_table(sid, name, df)
    loaded = store.load_tables(sid)
    assert set(loaded) == set(t)
    pd.testing.assert_frame_equal(loaded["orders"], t["orders"], check_dtype=False)


def test_mixed_type_column_is_saved_as_text(store):
    sid = store.create_session("s")
    df = pd.DataFrame({"mixed": [1, "two", 3.0, None], "n": [1, 2, 3, 4]})
    store.add_table(sid, "m", df)
    back = store.load_tables(sid)["m"]
    assert len(back) == 4 and list(back["n"]) == [1, 2, 3, 4]


def test_table_limit(store, monkeypatch):
    monkeypatch.setattr("modules.workspace.MAX_TABLES_PER_SESSION", 2)
    sid = store.create_session("s")
    store.add_table(sid, "a", df_small())
    store.add_table(sid, "b", df_small())
    store.add_table(sid, "a", df_small())          # replacing is still allowed
    with pytest.raises(ValueError):
        store.add_table(sid, "c", df_small())


def test_sessions_do_not_share_tables(store):
    s1, s2 = store.create_session("one"), store.create_session("two")
    store.add_table(s1, "t", df_small())
    assert store.list_tables(s2) == []


# ---------- relationships ----------
def test_relationships_persist_and_merge(store):
    sid = store.create_session("s")
    t = olist_like()
    assert store.load_relationships(sid) is None
    rels = detect_relationships(t)
    target = next(r for r in rels if r.label() == "orders.customer_id = customers.customer_id")
    target.status = "rejected"                       # user unticked it
    store.save_relationships(sid, rels)
    saved = store.load_relationships(sid)
    assert next(r for r in saved if r.label() == target.label()).status == "rejected"

    # tables change -> detector runs again -> the user's choice is kept
    merged = merge_relationships(saved, detect_relationships(t))
    assert next(r for r in merged if r.label() == target.label()).status == "rejected"
    # blocked many-to-many stays blocked
    assert all(r.status == "blocked" for r in merged if r.cardinality == "many_to_many")


def test_overview_table_covers_all_tables():
    t = olist_like()
    ov = overview_table(t)
    assert set(ov["table"]) == set(t)
    assert ov.set_index("table").loc["orders", "rows"] == 600


def test_suggested_questions_use_relationships_and_columns():
    from modules.suggestions import suggest_questions
    t = olist_like()
    rels = detect_relationships(t)
    ideas = suggest_questions(t, rels)
    assert "Total price by category" in ideas                     # measure in order_items, label in products
    assert len(ideas) == 3 and len(set(ideas)) == 3
    assert suggest_questions({"only": pd.DataFrame({"row_id": range(100)})}) == ["How many rows are in only?"]
