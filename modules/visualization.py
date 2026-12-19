"""Rule-based chart selection from the shape of the query result."""
import pandas as pd
import plotly.express as px

<<<<<<< HEAD
PALETTE = ["#4F46E5", "#06B6D4", "#F59E0B", "#10B981", "#EF4444", "#8B5CF6"]


def _style(fig):
    fig.update_layout(height=380, margin=dict(l=8, r=8, t=24, b=8), legend_title_text="",
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    return fig

=======
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2

def build_chart(df: pd.DataFrame, hint: str = "table"):
    if df is None or df.empty or (df.shape == (1, 1)) or hint == "table" and df.shape[1] > 6:
        return None
    dt = df.select_dtypes(include="datetime").columns.tolist()
    num = df.select_dtypes(include="number").columns.tolist()
    cat = [c for c in df.columns if c not in dt and c not in num]
<<<<<<< HEAD
    seq = {"color_discrete_sequence": PALETTE}

    if dt and num:
        return _style(px.line(df.sort_values(dt[0]), x=dt[0], y=num[:3], markers=True, **seq))
    if cat and num:
        d = df.head(30)
        if hint == "pie" and len(d) <= 8:
            return _style(px.pie(d, names=cat[0], values=num[0], **seq))
        return _style(px.bar(d, x=cat[0], y=num[0], **seq))
    if len(num) >= 2:
        return _style(px.scatter(df, x=num[0], y=num[1], **seq))
    if len(num) == 1 and len(df) > 5:
        return _style(px.histogram(df, x=num[0], **seq))
=======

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
>>>>>>> 7eebdd26770f4ea8aaab3991d553201c537db0f2
    return None
