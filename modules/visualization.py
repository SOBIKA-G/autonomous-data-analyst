"""Rule-based chart selection from the shape of the query result."""
import pandas as pd
import plotly.express as px


def build_chart(df: pd.DataFrame, hint: str = "table"):
    if df is None or df.empty or (df.shape == (1, 1)) or hint == "table" and df.shape[1] > 6:
        return None
    dt = df.select_dtypes(include="datetime").columns.tolist()
    num = df.select_dtypes(include="number").columns.tolist()
    cat = [c for c in df.columns if c not in dt and c not in num]

    if dt and num:
        d = df.sort_values(dt[0])
        return px.line(d, x=dt[0], y=num[:3], markers=True)
    if cat and num:
        d = df.head(30)
        if hint == "pie" and len(d) <= 8:
            return px.pie(d, names=cat[0], values=num[0])
        return px.bar(d, x=cat[0], y=num[0])
    if len(num) >= 2:
        return px.scatter(df, x=num[0], y=num[1])
    if len(num) == 1 and len(df) > 5:
        return px.histogram(df, x=num[0])
    return None
