# src/charts.py
"""Ranked bar charts in the app's style: one hue, direct labels, a table view next to every chart."""
import altair as alt
import pandas as pd
import streamlit as st

TEXT, MUTED = "#e6ebf3", "#97a3b8"


def ranked_bars(df: pd.DataFrame, category: str, value: str, color: str, value_title: str) -> alt.Chart:
    order = df.sort_values(value, ascending=False)[category].tolist()
    base = alt.Chart(df).encode(
        y=alt.Y(f"{category}:N", sort=order, title=None,
                axis=alt.Axis(ticks=False, domain=False, labelPadding=10, labelLimit=200)),
        x=alt.X(f"{value}:Q", title=None, axis=None, scale=alt.Scale(nice=False)),
    )
    bars = base.mark_bar(color=color, cornerRadiusEnd=4, size=16).encode(
        tooltip=[alt.Tooltip(f"{category}:N", title=category.capitalize()),
                 alt.Tooltip(f"{value}:Q", title=value_title)])
    labels = base.mark_text(align="left", dx=7, color=TEXT, fontSize=12.5).encode(text=f"{value}:Q")
    return ((bars + labels).properties(height=28 * len(df), width="container")
            .configure(background="transparent", font="IBM Plex Sans")
            .configure_view(stroke=None)
            .configure_axis(labelColor=MUTED, labelFontSize=13, grid=False))


def chart_with_table(df: pd.DataFrame, chart: alt.Chart, key: str) -> None:
    chart_tab, table_tab = st.tabs(["Chart", "Table"], key=f"tabs-{key}")
    with chart_tab:
        st.altair_chart(chart, theme=None, width="stretch")
    with table_tab:
        st.dataframe(df, hide_index=True, width="stretch")
