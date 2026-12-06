import pandas as pd
import streamlit as st

from modules import data_profiler as prof
from modules.data_loader import load_file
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
    c[1].metric("Columns", ov["columns"])
    c[2].metric("Duplicate rows", f"{ov['duplicate_rows']:,}")
    c[3].metric("Missing cells", f"{ov['total_missing_cells']:,}")
    c[4].metric("Memory (MB)", ov["memory_mb"])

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
