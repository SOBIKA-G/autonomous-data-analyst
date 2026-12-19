import pytest

from modules.join_validator import JoinValidationError, validate_joins
from modules.query_executor import UnsafeSQLError
from modules.relationships import detect_relationships, relationships_prompt
from modules.sources import FileSource
from tests.sample_data import olist_like


@pytest.fixture(scope="module")
def tables():
    return olist_like()


@pytest.fixture(scope="module")
def rels(tables):
    return detect_relationships(tables)


def by_label(rels, label):
    return next((r for r in rels if r.label() == label), None)


# ---------- detection ----------
def test_detects_core_relationships(rels):
    for label in ["orders.customer_id = customers.customer_id",
                  "order_items.order_id = orders.order_id",
                  "order_items.product_id = products.product_id",
                  "reviews.order_id = orders.order_id"]:
        r = by_label(rels, label)
        assert r is not None, label
        assert r.cardinality == "one_to_many" and r.status == "confirmed"


def test_orphans_counted(rels):
    r = by_label(rels, "orders.customer_id = customers.customer_id")
    assert r.orphan_rows == 6 and r.coverage >= 0.98


def test_generic_id_decoys_not_linked(rels):
    assert not any({"departments", "teams"} == {r.child_table, r.parent_table} for r in rels)


def test_renamed_key_found_but_needs_confirmation(rels):
    r = by_label(rels, "loyalty.cust_no = customers.customer_id")
    assert r is not None and r.cardinality == "one_to_one" and r.status == "proposed"


def test_many_to_many_blocked(rels):
    m = [r for r in rels if r.cardinality == "many_to_many"]
    assert any({r.child_table, r.parent_table} == {"order_items", "reviews"} for r in m)
    assert all(r.status == "blocked" for r in m)


def test_prompt_lists_only_confirmed(rels):
    text = relationships_prompt(rels, 8)
    assert "orders.customer_id = customers.customer_id" in text
    assert "loyalty.cust_no" not in text          # proposed, not confirmed
    assert "NEVER join these directly" in text


# ---------- validation ----------
def run(tables, rels, sql):
    return validate_joins(sql, tables, rels)


def test_valid_join_both_orders_and_aliases(tables, rels):
    for on in ["o.customer_id = c.customer_id", "c.customer_id = o.customer_id"]:
        rep = run(tables, rels, f"SELECT c.state, COUNT(*) n FROM orders o JOIN customers c ON {on} GROUP BY 1")
        assert [r.label() for r in rep.used] == ["orders.customer_id = customers.customer_id"]
        assert any("have no match" in w for w in rep.warnings)   # orphan warning


def test_three_table_join(tables, rels):
    sql = """SELECT p.category, SUM(i.price) FROM order_items i
             JOIN products p ON i.product_id = p.product_id
             JOIN orders o ON i.order_id = o.order_id GROUP BY 1"""
    assert len(run(tables, rels, sql).used) == 2


@pytest.mark.parametrize("sql,msg", [
    ("SELECT * FROM orders o JOIN customers c ON o.order_id = c.customer_id", "not a known relationship"),
    ("SELECT * FROM orders o, customers c", "without a condition"),
    ("SELECT * FROM orders o CROSS JOIN customers c", "without a condition"),
    ("SELECT * FROM order_items i JOIN reviews r ON i.order_id = r.order_id", "many-to-many"),
    ("SELECT * FROM orders NATURAL JOIN customers", "NATURAL"),
    ("SELECT * FROM orders o JOIN customers c ON o.order_total > 5", "must equate key"),
    ("SELECT * FROM loyalty l JOIN customers c ON l.cust_no = c.customer_id", "not confirmed"),
])
def test_bad_joins_rejected(tables, rels, sql, msg):
    with pytest.raises(JoinValidationError, match=msg):
        run(tables, rels, sql)


def test_using_join(tables, rels):
    assert run(tables, rels, "SELECT * FROM orders JOIN customers USING (customer_id)").used


def test_fan_out_warning_on_parent_aggregate(tables, rels):
    bad = run(tables, rels, "SELECT SUM(o.order_total) FROM orders o JOIN order_items i ON i.order_id = o.order_id")
    assert any("counted once per order_items row" in w for w in bad.warnings)
    ok = run(tables, rels, "SELECT SUM(i.price) FROM orders o JOIN order_items i ON i.order_id = o.order_id")
    assert not any("counted once" in w for w in ok.warnings)
    ok2 = run(tables, rels, "SELECT COUNT(DISTINCT o.order_id) FROM orders o JOIN order_items i ON i.order_id = o.order_id")
    assert not any("counted once" in w for w in ok2.warnings)


def test_aggregate_then_join_cte_is_allowed(tables, rels):
    sql = """WITH a AS (SELECT order_id, SUM(price) p FROM order_items GROUP BY 1),
                  b AS (SELECT order_id, AVG(score) s FROM reviews GROUP BY 1)
             SELECT a.order_id, p, s FROM a JOIN b ON a.order_id = b.order_id"""
    rep = run(tables, rels, sql)
    assert any("could not be verified" in w for w in rep.warnings)


def test_rejected_relationship_blocks_join(tables):
    rs = detect_relationships(tables)
    by_label(rs, "orders.customer_id = customers.customer_id").status = "rejected"
    with pytest.raises(JoinValidationError, match="not confirmed"):
        run(tables, rs, "SELECT * FROM orders o JOIN customers c ON o.customer_id = c.customer_id")


def test_no_relationships_means_no_joins(tables):
    with pytest.raises(UnsafeSQLError):
        FileSource(tables, relationships=[]).run_sql("SELECT * FROM orders o JOIN customers c ON o.customer_id = c.customer_id")


# ---------- end-to-end through FileSource ----------
def test_filesource_join_result_is_correct(tables, rels):
    src = FileSource(tables, relationships=rels)
    assert "CONFIRMED RELATIONSHIPS" in src.schema_prompt()
    df = src.run_sql("""SELECT c.state, COUNT(*) AS n FROM orders o
                        JOIN customers c ON o.customer_id = c.customer_id GROUP BY 1""")
    # inner join drops the 6 orphan orders
    assert df["n"].sum() == len(tables["orders"]) - 6
    assert src.last_lineage and src.last_warnings


def test_safe_pattern_matches_ground_truth(tables, rels):
    src = FileSource(tables, relationships=rels)
    got = src.run_sql("""WITH item_rev AS (SELECT order_id, SUM(price) AS rev FROM order_items GROUP BY 1)
                         SELECT SUM(r.rev) AS total FROM item_rev r JOIN orders o ON r.order_id = o.order_id""")
    assert round(float(got["total"][0]), 2) == round(float(tables["order_items"]["price"].sum()), 2)


def test_filesource_auto_detects_when_not_given(tables):
    src = FileSource(tables)   # relationships=None -> auto-detect
    assert len(src.run_sql("SELECT * FROM orders o JOIN customers c ON o.customer_id = c.customer_id")) > 0


def test_subclass_without_init_still_works(tables):
    class Sub(FileSource):               # like MongoSource: does not call FileSource.__init__
        def __init__(self, t):
            self._tables = t
            self._schema = "x"
    s = Sub(tables)
    assert s.dialect == "duckdb" and len(s.run_sql("SELECT COUNT(*) AS n FROM orders")) == 1
