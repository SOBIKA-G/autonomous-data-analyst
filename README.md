# Autonomous Data Analyst (Phase 1-3)

Upload CSV/Excel files -> auto-profile -> ask questions in plain English -> get SQL, a chart and a short explanation.

## Run
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add OPENAI_API_KEY
streamlit run app.py
pytest -q                   # no API key needed
```

## Flow
upload -> `data_loader` (clean names, parse dates) -> `data_profiler` + `data_understanding` (roles, schema text)
-> `question_processor` (LLM writes DuckDB SQL, one self-repair retry) -> `query_executor` (validate + run)
-> `visualization` (rule-based chart) -> LLM explains using only the returned rows.

## Design decisions (good interview material)
- **SQL over LLM-written pandas:** SQL can be parsed and validated with sqlglot; arbitrary Python cannot be made safe.
- **Defence in depth:** single SELECT only, known tables only, blocked file/table functions, DuckDB `enable_external_access=false`, row limit, timeout.
- **Privacy:** only schema + small value samples go to the LLM for SQL generation; the explanation step sees at most 30 result rows.
- **Grounded explanations:** the explainer prompt forbids claims beyond the result rows.
- **Dataset-agnostic:** no hardcoded column names; roles are inferred from dtype and cardinality.

## Known limitations
- Joins across tables rely on the LLM guessing keys from `*_id` names (Phase 4: relationship inference + user confirmation).
- No statistical testing yet (Phase 3 extension). Datasets live in memory (fine up to ~1-2 GB).

## Next
1. Eval set: 30-50 labeled questions on Olist, measure execution accuracy and result match.
2. Statistical agent (correlation, t-test, anomaly detection) and a router for "why" questions.
3. PostgreSQL connector, relationship inference, LangGraph, then Kafka/Delta.
