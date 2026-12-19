<<<<<<< HEAD
import html
import inspect
import io
import os

=======
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2
import pandas as pd
import streamlit as st

from modules import data_profiler as prof
from modules.data_loader import load_file
<<<<<<< HEAD
from modules.data_understanding import infer_column_roles
from modules.question_processor import explain_result, run_analysis
from modules.relationships import detect_relationships
from modules.sources import FileSource
from modules.suggestions import suggest_questions
from modules.visualization import build_chart
from modules.workspace import WorkspaceStore, merge_relationships

OWNER = "local"          # becomes the logged-in user's id when login is added
PROFILE_ROWS = 50_000    # profile/preview is computed on at most this many rows

st.set_page_config(page_title="Autonomous Data Analyst", page_icon="📊", layout="wide")

_CSS = """
<style>
.block-container {padding-top: 3.2rem;}
[data-testid="stMetric"] {border: 1px solid rgba(128,128,128,.28); border-radius: 12px; padding: .7rem 1rem;}
[data-testid="stMetricLabel"] p {font-size: .8rem; opacity: .75;}
.app-title {font-size: 1.6rem; font-weight: 700; letter-spacing: -.01em; line-height: 1.2;}
.app-sub {opacity: .8; font-size: .9rem; margin: .25rem 0 1rem 0;}
.pill {display: inline-block; padding: .08rem .65rem; border-radius: 999px; font-weight: 600; font-size: .82rem;
       background: rgba(79,70,229,.14); color: #4F46E5;}
</style>
"""



def _wide(fn) -> dict:
    """Full-width kwargs: `width` on new Streamlit, `use_container_width` on older versions."""
    return {"width": "stretch"} if "width" in inspect.signature(fn).parameters else {"use_container_width": True}


_WIDE = _wide(st.button)


def _menu(label: str, wide: bool = False):
    """A small pop-up menu; falls back to an expander on Streamlit versions without st.popover."""
    if hasattr(st, "popover"):
        return st.popover(label, **(_wide(st.popover) if wide else {}))
    return st.expander(label)


# ---------------------------------------------------------------- storage & caching
@st.cache_resource
def get_store(root: str) -> WorkspaceStore:
    return WorkspaceStore(root)


store = get_store(os.getenv("WORKSPACE_DIR", "workspaces"))


@st.cache_resource(max_entries=64, show_spinner=False)
def _read_table(path: str, version: int) -> pd.DataFrame:   # `version` busts the cache when the file changes
    return pd.read_parquet(path)


def load_tables(sid: str) -> tuple[dict[str, pd.DataFrame], list]:
    metas = store.list_tables(sid, OWNER)
    return {m.name: _read_table(str(store.table_path(sid, m.name)), m.mtime) for m in metas}, metas


@st.cache_resource(max_entries=16, show_spinner="Preparing session...")
def _build_source(sid: str, versions: tuple, _tables: dict) -> FileSource:
    return FileSource(_tables, name=f"session {sid[:6]}")


@st.cache_data(max_entries=64, show_spinner=False)
def _overview(sid: str, versions: tuple) -> pd.DataFrame:
    return prof.overview_table(load_tables(sid)[0])


def flash(kind: str, msg: str):
    st.session_state.setdefault("flash", []).append((kind, msg))


# ---------------------------------------------------------------- relationships (saved per session)
def refresh_rels(sid: str, tables: dict, reset: bool = False):
    """Re-detect after tables change; keep the user's earlier choices unless reset=True."""
    new = detect_relationships(tables) if len(tables) > 1 else []
    rels = new if reset else merge_relationships(store.load_relationships(sid, OWNER) or [], new)
    store.save_relationships(sid, rels, OWNER)
    st.session_state.setdefault("rels", {})[sid] = rels
    for k in [k for k in st.session_state if str(k).startswith(f"rel_{sid}_")]:
        del st.session_state[k]   # let the checkboxes re-initialise from the new statuses
    return rels


def get_rels(sid: str, tables: dict):
    cache = st.session_state.setdefault("rels", {})
    if sid not in cache:
        saved = store.load_relationships(sid, OWNER)
        cache[sid] = saved if saved is not None else refresh_rels(sid, tables)
    return cache[sid]


def _toggle_rel(sid: str, label: str):
    rels = st.session_state["rels"][sid]
    for r in rels:
        if r.label() == label:
            r.status = "confirmed" if st.session_state[f"rel_{sid}_{label}"] else "rejected"
    store.save_relationships(sid, rels, OWNER)


# ---------------------------------------------------------------- session callbacks
def _open_session(sid: str):
    st.session_state.sid = sid


def _create_session():
    name = st.session_state.get("new_session_name", "").strip() or "New session"
    st.session_state.sid = store.create_session(name, OWNER)
    st.session_state.new_session_name = ""


def _rename_session(sid: str):
    try:
        store.rename_session(sid, st.session_state.get(f"rename_{sid}", ""), OWNER)
    except ValueError as e:
        flash("error", str(e))


def _delete_session(sid: str):
    if not st.session_state.get(f"confirm_del_{sid}"):
        return
    store.delete_session(sid, OWNER)
    st.session_state.get("rels", {}).pop(sid, None)
    if st.session_state.get("sid") == sid:
        st.session_state.sid = None   # the next run opens the first remaining session, if any


# ---------------------------------------------------------------- sidebar: sessions
sessions = store.list_sessions(OWNER)
if st.session_state.get("sid") not in {x.id for x in sessions}:
    st.session_state.sid = sessions[0].id if sessions else None
sid = st.session_state.sid
current = next((x for x in sessions if x.id == sid), None)

with st.sidebar:
    st.header("Sessions")
    if not sessions:
        st.caption("No sessions yet")                      # placeholder until the first session exists
    for x in sessions:                                      # click a name to open it; ⋮ for rename / delete
        c_open, c_menu = st.columns([5, 2])
        c_open.button(f"{x.name} ({x.n_tables})", key=f"open_{x.id}", help=f"{x.n_tables} table{'' if x.n_tables == 1 else 's'}",
                      type="primary" if x.id == sid else "secondary", on_click=_open_session, args=(x.id,), **_WIDE)
        with c_menu, _menu("⋮"):
            st.text_input("Rename", value=x.name, key=f"rename_{x.id}")
            st.button("Save name", key=f"save_{x.id}", on_click=_rename_session, args=(x.id,))
            st.divider()
            ok = st.checkbox("Confirm delete (removes its tables)", key=f"confirm_del_{x.id}")
            st.button("Delete session", key=f"del_{x.id}", type="primary", disabled=not ok,
                      on_click=_delete_session, args=(x.id,))

    with _menu("＋ New session", wide=True):
        st.text_input("Session name", key="new_session_name", placeholder="e.g. Olist e-commerce")
        st.button("Create", key="create_session_btn", type="primary", on_click=_create_session)

    st.divider()
    if current is None:
        st.caption("Create a session to add tables.")
    else:
        st.subheader("Add tables")
        st.session_state.setdefault("up_n", 0)
        files = st.file_uploader("CSV / Excel (multiple allowed)", type=["csv", "xlsx", "xls"],
                                 accept_multiple_files=True, key=f"uploader_{st.session_state.up_n}")
        if st.button("Add to session", disabled=not files, type="primary", **_WIDE):
            added, replaced, errors = [], [], []
            with st.spinner("Saving tables..."):
                for f in files:
                    try:
                        buf = io.BytesIO(f.getvalue())
                        buf.name = f.name
                        for tname, df in load_file(buf).items():
                            (replaced if store.has_table(sid, tname, OWNER) else added).append(tname)
                            store.add_table(sid, tname, df, source_file=f.name, owner=OWNER)
                    except Exception as e:
                        errors.append(f"{f.name}: {e}")
                tables_now, _ = load_tables(sid)
                refresh_rels(sid, tables_now)
            if added:
                flash("success", "Added: " + ", ".join(added))
            if replaced:
                flash("info", "Replaced existing table(s): " + ", ".join(replaced))
            for e in errors:
                flash("error", e)
            st.session_state.up_n += 1   # new key = empty uploader
            st.rerun()

# ---------------------------------------------------------------- main
st.markdown(_CSS, unsafe_allow_html=True)
st.markdown('<div class="app-title">📊 Autonomous Data Analyst</div>', unsafe_allow_html=True)
for kind, msg in st.session_state.pop("flash", []):
    getattr(st, kind)(msg)
if current is None:
    st.info("No session yet. Open **＋ New session** in the sidebar to create one, then add your tables.")
    st.stop()
st.markdown(f'<div class="app-sub">Session &nbsp;<span class="pill">{html.escape(current.name)}</span></div>',
            unsafe_allow_html=True)

tables, metas = load_tables(sid)
if not tables:
    st.info("This session has no tables yet. Add CSV or Excel files from the sidebar.")
    st.stop()

versions = tuple((m.name, m.mtime) for m in metas)
rels = get_rels(sid, tables)
source = _build_source(sid, versions, tables)
source.set_relationships(rels)

tab_tables, tab_rel, tab_ask = st.tabs(["📋  Tables & profile", "🔗  Relationships", "💬  Ask questions"])

# ---------- tables & profile ----------
with tab_tables:
    meta_by_name = {m.name: m for m in metas}
    k = st.columns(3)
    k[0].metric("Tables", len(tables))
    k[1].metric("Total rows", f"{sum(m.rows for m in metas):,}")
    k[2].metric("Active relationships", sum(r.status == "confirmed" for r in rels))

    selected = st.radio("Select a table to profile", list(tables), horizontal=True, key=f"sel_{sid}",
                        format_func=lambda n: f"{n}  ({meta_by_name[n].rows:,} rows)")
    full_rows = meta_by_name[selected].rows
    df = source.sample(selected, PROFILE_ROWS)
    st.subheader(f"Profile: {selected}")
    if full_rows > len(df):
        st.caption(f"Preview and profile use the first {len(df):,} of {full_rows:,} rows.")
    if meta_by_name[selected].source_file:
        st.caption(f"Source file: {meta_by_name[selected].source_file}")

    ov = prof.overview(df)
    c = st.columns(5)
    c[0].metric("Rows", f"{full_rows:,}")
=======
from modules.data_understanding import build_schema_prompt, infer_column_roles
from modules.question_processor import explain_result, run_analysis
from modules.visualization import build_chart

st.set_page_config(page_title="Autonomous Data Analyst", layout="wide")
st.title("Autonomous Data Analyst")
st.caption("Upload CSV/Excel files, review the data profile, then ask questions in plain English.")

# ---------- Upload ----------
files = st.sidebar.file_uploader("Upload CSV / Excel", type=["csv", "xlsx", "xls"], accept_multiple_files=True)
if not files:
    st.info("Upload one or more files to begin.")
    st.stop()


@st.cache_data(show_spinner="Loading files...")
def _load(names_and_bytes):
    import io
    tables = {}
    for name, data in names_and_bytes:
        buf = io.BytesIO(data)
        buf.name = name
        tables.update(load_file(buf))
    return tables


tables: dict[str, pd.DataFrame] = _load([(f.name, f.getvalue()) for f in files])
if not tables:
    st.error("No readable data found in the uploaded files.")
    st.stop()

schema = build_schema_prompt(tables)
tab_profile, tab_ask = st.tabs(["Data profile", "Ask questions"])

# ---------- Phase 1: profiling ----------
with tab_profile:
    name = st.selectbox("Table", list(tables))
    df = tables[name]
    ov = prof.overview(df)
    c = st.columns(5)
    c[0].metric("Rows", f"{ov['rows']:,}")
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2
    c[1].metric("Columns", ov["columns"])
    c[2].metric("Duplicate rows", f"{ov['duplicate_rows']:,}")
    c[3].metric("Missing cells", f"{ov['total_missing_cells']:,}")
    c[4].metric("Memory (MB)", ov["memory_mb"])

<<<<<<< HEAD
    p_prev, p_cols, p_stats = st.tabs(["Preview", "Columns", "Statistics"])
    with p_prev:
        st.dataframe(df.head(50), hide_index=True)
    with p_cols:
        cols = prof.column_table(df)
        cols["role"] = cols["column"].map(infer_column_roles(df))
        st.dataframe(cols, hide_index=True)
    with p_stats:
        shown = False
        for title, frame in [("Numeric columns", prof.numeric_summary(df)),
                             ("Categorical columns", prof.categorical_summary(df)),
                             ("Date columns", prof.datetime_summary(df))]:
            if not frame.empty:
                shown = True
                st.markdown(f"**{title}**")
                st.dataframe(frame)
        if not shown:
            st.caption("No numeric, categorical or date columns to summarise.")

    with st.expander("Compare all tables"):
        st.dataframe(_overview(sid, versions), hide_index=True)

    with st.expander("Remove this table"):
        ok = st.checkbox(f"Yes, remove '{selected}' from this session", key=f"confirm_rm_{sid}_{selected}")
        if st.button("Remove table", disabled=not ok):
            store.remove_table(sid, selected, OWNER)
            st.session_state.pop(f"sel_{sid}", None)
            remaining, _ = load_tables(sid)
            refresh_rels(sid, remaining)
            flash("success", f"Removed table: {selected}")
            st.rerun()

# ---------- relationships ----------
_TYPE = {"one_to_many": "many → one", "one_to_one": "one ↔ one", "many_to_many": "many ↔ many"}
_W = [0.7, 4.3, 1.5, 1.1, 1.3, 1.3]

with tab_rel:
    if len(tables) < 2:
        st.info("Add at least two tables to link them. Single-table analysis needs no relationships.")
    elif not rels:
        st.warning("No relationships were detected, so joins between these tables are blocked. "
                   "Check that the key columns hold matching values (for example customer_id in both tables).")
    else:
        active = sum(r.status == "confirmed" for r in rels)
        st.markdown(f"**{active} of {len(rels)}** detected relationships are active. "
                    "Only ticked links can be used for joins, and your choices are saved with the session.")
        for col, title in zip(st.columns(_W), ["Use", "Relationship", "Type", "Match", "Unmatched", "Confidence"]):
            col.caption(title)
        for r in rels:
            cols = st.columns(_W)
            key, blocked = f"rel_{sid}_{r.label()}", r.cardinality == "many_to_many"
            if blocked:
                cols[0].checkbox(r.label(), value=False, disabled=True, key=key, label_visibility="collapsed")
            else:
                cols[0].checkbox(r.label(), value=r.status == "confirmed", key=key, on_change=_toggle_rel,
                                 args=(sid, r.label()), label_visibility="collapsed")
            cols[1].markdown(f"`{r.child_table}.{r.child_col}` → `{r.parent_table}.{r.parent_col}`")
            cols[2].write(_TYPE[r.cardinality])
            cols[3].write(f"{r.coverage:.1%}")
            cols[4].write(f"{r.orphan_rows:,}")
            cols[5].write("⛔ blocked" if blocked else f"{r.confidence:.2f}")
        st.caption("Type reads child → parent. Many-to-many links are always blocked: joining them directly "
                   "multiplies rows and inflates totals.")
    if len(tables) > 1 and st.button("Re-detect from scratch (resets your choices)"):
        refresh_rels(sid, tables, reset=True)
        st.rerun()

# ---------- ask questions ----------
def _queue(question: str | None = None):
    if question is not None:
        st.session_state[f"q_{st.session_state.sid}"] = question
    st.session_state["run_q"] = True


def _answer(question: str) -> dict:
    ans = {"question": question, "fatal": None, "res": None, "text": ""}
    try:
        ans["res"] = run_analysis(question, source)
        res = ans["res"]
        if res["sql"] and not res["error"]:
            try:
                ans["text"] = explain_result(question, res["sql"], res["df"])
            except Exception as e:
                ans["text"] = f"(Explanation unavailable: {e})"
    except Exception as e:
        ans["fatal"] = str(e)
    return ans


def _render_answer(ans: dict):
    st.markdown(f"**Question:** {ans['question']}")
    if ans["fatal"]:
        st.error(f"LLM call failed: {ans['fatal']}")
        return
    res = ans["res"]
    if not res["sql"]:
        st.warning(res["note"] or "This question can't be answered from this session's data.")
        return
    if res["error"]:
        st.error(f"Could not produce a valid query after {res['attempts']} attempts: {res['error']}")
        if "relationship" in res["error"].lower() or "join" in res["error"].lower():
            st.info("Check the **Relationships** tab: the needed link may be missing or unticked.")
        st.code(res["sql"], language="sql")
        return
    result = res["df"]
    with st.container(border=True):
        st.markdown("**Answer**")
        st.write(ans["text"])
        if res["note"]:
            st.caption(f"Assumption: {res['note']}")
        for w in res["warnings"]:
            st.warning(w)
        if res["lineage"]:
            st.caption(" | ".join(res["lineage"]))
    fig = build_chart(result, res["chart_hint"])
    names = (["Chart"] if fig else []) + ["Table", "SQL"]
    panes = dict(zip(names, st.tabs(names)))
    if fig:
        with panes["Chart"]:
            st.plotly_chart(fig)
    with panes["Table"]:
        st.dataframe(result, hide_index=True)
        st.download_button("Download result (CSV)", result.to_csv(index=False), "result.csv")
    with panes["SQL"]:
        st.code(res["sql"], language="sql")


with tab_ask:
    qkey = f"q_{sid}"
    q_col, b_col = st.columns([6, 1])
    q_col.text_input("Question", key=qkey, label_visibility="collapsed", on_change=_queue,
                     placeholder="Ask anything about this session's data, e.g. Show monthly revenue")
    b_col.button("Analyze", type="primary", on_click=_queue, **_WIDE)

    ideas = suggest_questions(tables, rels)
    st.caption("Try one of these:")
    for col, (i, idea) in zip(st.columns(len(ideas)), enumerate(ideas)):
        col.button(idea, key=f"idea_{sid}_{i}", help=idea, on_click=_queue, args=(idea,), **_WIDE)

    if st.session_state.pop("run_q", False) and st.session_state.get(qkey, "").strip():
        with st.spinner("Analyzing..."):
            st.session_state.setdefault("answers", {})[sid] = _answer(st.session_state[qkey].strip())
    if sid in st.session_state.get("answers", {}):
        st.divider()
        _render_answer(st.session_state["answers"][sid])
=======
    st.subheader("Preview")
    st.dataframe(df.head(50), use_container_width=True)

    st.subheader("Columns")
    cols = prof.column_table(df)
    cols["role"] = cols["column"].map(infer_column_roles(df))
    st.dataframe(cols, use_container_width=True)

    for title, frame in [("Numeric summary", prof.numeric_summary(df)),
                         ("Categorical summary", prof.categorical_summary(df)),
                         ("Date columns", prof.datetime_summary(df))]:
        if not frame.empty:
            st.subheader(title)
            st.dataframe(frame, use_container_width=True)

# ---------- Phase 2/3: question answering ----------
with tab_ask:
    question = st.text_input("Ask a question about your data", placeholder="e.g. Show monthly revenue")
    if st.button("Analyze", type="primary") and question:
        with st.spinner("Thinking..."):
            try:
                res = run_analysis(question, tables, schema)
            except Exception as e:
                st.error(f"LLM call failed: {e}")
                st.stop()

        if not res["sql"]:
            st.warning(res["note"] or "This question can't be answered from the uploaded data.")
        elif res["error"]:
            st.error(f"Could not produce a valid query after {res['attempts']} attempts: {res['error']}")
            st.code(res["sql"], language="sql")
        else:
            result = res["df"]
            st.subheader("Answer")
            st.write(explain_result(question, res["sql"], result))
            if res["note"]:
                st.caption(f"Assumption: {res['note']}")
            fig = build_chart(result, res["chart_hint"])
            if fig:
                st.plotly_chart(fig, use_container_width=True)
            st.dataframe(result, use_container_width=True)
            st.download_button("Download result (CSV)", result.to_csv(index=False), "result.csv")
            with st.expander("SQL used"):
                st.code(res["sql"], language="sql")
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2
