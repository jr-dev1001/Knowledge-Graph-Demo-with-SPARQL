# src/app.py
"""Quillmoor knowledge graph: explore a fictional company's people, projects and skills with SPARQL.

Run with:  streamlit run src/app.py
"""
import streamlit as st

import navigation
import state
import ui
from views import explore, learn, overview, query, schema_page

st.set_page_config(page_title="Quillmoor knowledge graph", page_icon=":material/hub:", layout="wide")
state.init()
ui.load_css()
st.logo(str(ui.LOGO), size="large")

navigation.PAGES.update({
    "overview": st.Page(overview.render, title="Overview", url_path="overview", default=True),
    "explore": st.Page(explore.render, title="Explore", url_path="explore"),
    "query": st.Page(query.render, title="Query", url_path="query"),
    "schema": st.Page(schema_page.render, title="Schema", url_path="schema"),
    "learn": st.Page(learn.render, title="Learn", url_path="learn"),
})
st.navigation(list(navigation.PAGES.values()), position="top").run()
