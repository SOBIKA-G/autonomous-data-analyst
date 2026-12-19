"""End-to-end UI checks with Streamlit's AppTest (file upload itself can't be simulated, so tables are pre-loaded)."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from modules.workspace import WorkspaceStore
from tests.sample_data import olist_like

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def ws(tmp_path, monkeypatch):
    root = tmp_path / "ws"
    monkeypatch.setenv("WORKSPACE_DIR", str(root))
    return WorkspaceStore(root)


def run(timeout=60):
    at = AppTest.from_file(APP, default_timeout=timeout)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def test_no_sessions_shows_placeholder_and_creates_nothing(ws):
    at = run()
    assert ws.list_sessions() == []                                   # nothing is auto-created
    assert "No sessions yet" in [c.value for c in at.sidebar.caption]
    assert any("No session yet" in i.value for i in at.info)
    assert at.button(key="create_session_btn")                        # the + New session entry is available


def test_profile_shown_for_every_table_by_clicking(ws):
    sid = ws.create_session("Olist")
    t = olist_like()
    for name in ("customers", "orders", "order_items"):
        ws.add_table(sid, name, t[name])
    at = run()

    # overview lists all three tables
    overview = next(d.value for d in at.dataframe if "missing cells" in d.value.columns)
    assert set(overview["table"]) == {"customers", "orders", "order_items"}

    # click each table in turn: its own profile appears
    assert len(at.radio[0].options) == 3
    for name in ("customers", "orders", "order_items"):
        option = next(o for o in at.radio[0].options if o.split("  (")[0] == name)
        at = at.radio[0].set_value(option).run()          # re-fetch the widget after every run
        assert not at.exception
        assert any(f"Profile: {name}" in s.value for s in at.subheader), name


def session_buttons(at):
    return [b for b in at.button if b.key and b.key.startswith("open_")]


def test_sidebar_lists_sessions_with_menu_then_new_session_entry(ws):
    a, b = ws.create_session("Alpha"), ws.create_session("Beta")
    at = run()
    assert [x.label for x in session_buttons(at)] == ["Alpha (0)", "Beta (0)"]
    keys = [x.key for x in at.button if x.key]
    # each session has its own menu (rename + delete) ...
    for sid in (a, b):
        assert f"save_{sid}" in keys and f"del_{sid}" in keys
    # ... and "+ New session" comes after the whole list
    assert keys.index("create_session_btn") > keys.index(f"del_{b}")
    assert session_buttons(at)[0].proto.type == "primary"            # open session highlighted
    assert "No sessions yet" not in [c.value for c in at.sidebar.caption]


def test_click_session_to_open_it(ws):
    a, b = ws.create_session("Alpha"), ws.create_session("Beta")
    ws.add_table(b, "customers", olist_like()["customers"])
    at = run()
    assert at.session_state.sid == a and any("no tables yet" in i.value for i in at.info)
    at.button(key=f"open_{b}").click().run()
    assert not at.exception
    assert at.session_state.sid == b
    assert at.radio[0].options[0].startswith("customers")
    assert session_buttons(at)[1].proto.type == "primary"


def test_create_first_session_from_placeholder(ws):
    at = run()
    at.text_input(key="new_session_name").set_value("Olist")
    at.button(key="create_session_btn").click().run()
    assert not at.exception
    assert [s.name for s in ws.list_sessions()] == ["Olist"]
    assert at.session_state.sid == ws.list_sessions()[0].id            # opened automatically
    assert "No sessions yet" not in [c.value for c in at.sidebar.caption]


def test_create_second_session_switches_to_it(ws):
    ws.create_session("Alpha")
    at = run()
    at.text_input(key="new_session_name").set_value("Second")
    at.button(key="create_session_btn").click().run()
    assert [s.name for s in ws.list_sessions()] == ["Alpha", "Second"]
    assert at.session_state.sid == ws.list_sessions()[1].id
    assert any("no tables yet" in i.value for i in at.info)


def test_blank_name_gets_default(ws):
    at = run()
    at.button(key="create_session_btn").click().run()
    assert [s.name for s in ws.list_sessions()] == ["New session"]


def test_rename_from_menu(ws):
    sid = ws.create_session("Old")
    at = run()
    at.text_input(key=f"rename_{sid}").set_value("Renamed")
    at.button(key=f"save_{sid}").click().run()
    assert not at.exception
    assert ws.list_sessions()[0].name == "Renamed"
    assert session_buttons(at)[0].label.startswith("Renamed")


def test_rename_to_existing_name_shows_error(ws):
    ws.create_session("Alpha")
    b = ws.create_session("Beta")
    at = run()
    at.text_input(key=f"rename_{b}").set_value("Alpha")
    at.button(key=f"save_{b}").click().run()
    assert [s.name for s in ws.list_sessions()] == ["Alpha", "Beta"]
    assert any("already have a session" in e.value for e in at.error)


def test_delete_needs_confirmation(ws):
    a = ws.create_session("A")
    ws.create_session("B")
    at = run()
    assert at.button(key=f"del_{a}").disabled                           # greyed out until confirmed
    at.checkbox(key=f"confirm_del_{a}").check().run()
    assert not at.button(key=f"del_{a}").disabled


def test_delete_open_session_opens_the_next_one(ws):
    keep, drop = ws.create_session("Keep"), ws.create_session("Drop")
    ws.add_table(drop, "t", olist_like()["customers"])
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state.sid = drop
    at.run()
    at.checkbox(key=f"confirm_del_{drop}").check().run()
    at.button(key=f"del_{drop}").click().run()
    assert not at.exception
    assert [s.id for s in ws.list_sessions()] == [keep]
    assert at.session_state.sid == keep
    assert not (ws.root / drop).exists()                                # files removed too


def test_delete_other_session_keeps_current_open(ws):
    a, b = ws.create_session("A"), ws.create_session("B")
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state.sid = a
    at.run()
    at.checkbox(key=f"confirm_del_{b}").check().run()
    at.button(key=f"del_{b}").click().run()
    assert [s.id for s in ws.list_sessions()] == [a]
    assert at.session_state.sid == a


def test_deleting_last_session_brings_back_placeholder(ws):
    only = ws.create_session("Only")
    at = run()
    at.checkbox(key=f"confirm_del_{only}").check().run()
    at.button(key=f"del_{only}").click().run()
    assert not at.exception
    assert ws.list_sessions() == []
    assert "No sessions yet" in [c.value for c in at.sidebar.caption]
    assert any("No session yet" in i.value for i in at.info)


def test_remove_table_updates_session_and_relationships(ws):
    sid = ws.create_session("Olist")
    t = olist_like()
    for name in ("customers", "orders"):
        ws.add_table(sid, name, t[name])
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state.sid = sid
    at.run()
    assert any("orders.customer_id = customers.customer_id" in c.label for c in at.checkbox)

    at.radio[0].set_value([o for o in at.radio[0].options if o.startswith("orders")][0]).run()
    at.checkbox(key=f"confirm_rm_{sid}_orders").check().run()
    [b for b in at.button if b.label == "Remove table"][0].click().run()
    assert not at.exception
    assert [m.name for m in ws.list_tables(sid)] == ["customers"]
    assert ws.load_relationships(sid) == []
    assert any("Removed table: orders" in s.value for s in at.success)


def test_relationship_choice_is_saved(ws):
    sid = ws.create_session("Olist")
    t = olist_like()
    for name in ("customers", "orders"):
        ws.add_table(sid, name, t[name])
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state.sid = sid
    at.run()
    label = "orders.customer_id = customers.customer_id"
    at.checkbox(key=f"rel_{sid}_{label}").uncheck().run()
    assert not at.exception
    saved = {r.label(): r.status for r in ws.load_relationships(sid)}
    assert saved[label] == "rejected"


# ---------- ask flow (LLM mocked) ----------
from modules import question_processor as qp

GOOD_SQL = ("SELECT c.state, SUM(i.price) AS revenue FROM order_items i JOIN orders o ON i.order_id = o.order_id "
            "JOIN customers c ON o.customer_id = c.customer_id GROUP BY 1 ORDER BY 2 DESC")


def olist_session(ws, name="Olist"):
    sid = ws.create_session(name)
    t = olist_like()
    for n in ("customers", "orders", "order_items", "products"):
        ws.add_table(sid, n, t[n])
    return sid


def open_session(sid):
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state.sid = sid
    at.run()
    assert not at.exception
    return at


def test_ask_shows_answer_chart_and_persists_across_reruns(ws, monkeypatch):
    monkeypatch.setattr(qp.llm_client, "chat_json", lambda s, u: {"sql": GOOD_SQL, "chart_hint": "bar", "note": "sum of prices"})
    monkeypatch.setattr(qp.llm_client, "chat_text", lambda s, u: "SP earns the most.")
    sid = olist_session(ws)
    at = open_session(sid)
    at.text_input(key=f"q_{sid}").set_value("revenue by state")
    at.button[[b.label for b in at.button].index("Analyze")].click().run()
    assert not at.exception
    assert any("SP earns the most." in m.value for m in at.markdown)
    assert any("Joined on orders.customer_id = customers.customer_id" in c.value for c in at.caption)
    assert any("have no match" in w.value for w in at.warning)          # orphan warning is shown
    # the answer survives an unrelated rerun (e.g. clicking another table)
    at.radio[0].set_value(at.radio[0].options[1]).run()
    assert any("SP earns the most." in m.value for m in at.markdown)


def test_suggestion_button_runs_that_question(ws, monkeypatch):
    seen = []
    monkeypatch.setattr(qp.llm_client, "chat_json", lambda s, u: seen.append(u) or {"sql": GOOD_SQL, "chart_hint": "bar"})
    monkeypatch.setattr(qp.llm_client, "chat_text", lambda s, u: "ok")
    sid = olist_session(ws)
    at = open_session(sid)
    idea = at.button(key=f"idea_{sid}_0")
    label = idea.label
    idea.click().run()
    assert not at.exception and seen and f"QUESTION: {label}" in seen[0]


def test_unanswerable_question_shows_note(ws, monkeypatch):
    monkeypatch.setattr(qp.llm_client, "chat_json", lambda s, u: {"sql": "", "note": "no revenue column"})
    sid = olist_session(ws)
    at = open_session(sid)
    at.text_input(key=f"q_{sid}").set_value("revenue by department")
    at.button[[b.label for b in at.button].index("Analyze")].click().run()
    assert any("no revenue column" in w.value for w in at.warning)


def test_llm_failure_is_shown_not_crashed(ws, monkeypatch):
    def boom(s, u):
        raise RuntimeError("quota exceeded")
    monkeypatch.setattr(qp.llm_client, "chat_json", boom)
    sid = olist_session(ws)
    at = open_session(sid)
    at.text_input(key=f"q_{sid}").set_value("anything")
    at.button[[b.label for b in at.button].index("Analyze")].click().run()
    assert not at.exception and any("quota exceeded" in e.value for e in at.error)


def test_answers_are_per_session(ws, monkeypatch):
    monkeypatch.setattr(qp.llm_client, "chat_json", lambda s, u: {"sql": GOOD_SQL, "chart_hint": "bar"})
    monkeypatch.setattr(qp.llm_client, "chat_text", lambda s, u: "answer for A")
    a = olist_session(ws, "A")
    b = olist_session(ws, "B")
    at = open_session(a)
    at.text_input(key=f"q_{a}").set_value("q")
    at.button[[x.label for x in at.button].index("Analyze")].click().run()
    assert any("answer for A" in m.value for m in at.markdown)
    at.button(key=f"open_{b}").click().run()
    assert not any("answer for A" in m.value for m in at.markdown)       # B starts clean
