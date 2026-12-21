# src/views/overview.py
"""Overview: one fact set large, what the graph contains, and the questions it answers."""
import random

import pandas as pd
import streamlit as st
from rdflib import RDFS
from rdflib.namespace import FOAF

import charts
import navigation
import state
import ui
from examples import QUESTIONS
from kg import EX, KIND_BY_KEY, counts

def _hero_fact(g):
    """A person leading an active project: the most characteristic fact in this company."""
    facts = sorted((str(g.value(p, FOAF.name)), str(g.value(proj, RDFS.label)))
                   for p, proj in g.subject_objects(EX.leads)
                   if str(g.value(proj, EX.status)) == "Active")
    if "hero_fact" not in st.session_state or st.session_state.hero_fact not in facts:
        st.session_state.hero_fact = random.choice(facts) if facts else ("Someone", "something")
    return st.session_state.hero_fact


def open_in_editor(query: str) -> None:
    st.session_state.editor = query
    st.session_state.pending = None
    navigation.go("query")


def render() -> None:
    g = st.session_state.graph
    c = counts(g)
    person, project = _hero_fact(g)
    lede = (f"This is one of <strong>{len(g):,} facts</strong> about Quillmoor, a fictional software company of "
            f"{c['employee']} people. Each fact links two things, like a person to the project they lead. "
            "Follow the links to see who knows what, who works with whom, and where a team is short of a skill.")
    st.html(ui.hero((KIND_BY_KEY["employee"], person), "leads", (KIND_BY_KEY["project"], project), lede))

    with st.container(horizontal=True, gap="small"):
        if st.button("Explore the graph", type="primary"):
            navigation.go("explore")
        if st.button("Write a query"):
            navigation.go("query")
        if st.button("Learn how it's built", type="tertiary", icon=":material/school:"):
            navigation.go("learn")
    st.html(ui.census(c))

    ui.section("Questions this graph answers",
               "Each answer below is computed live from the graph. Open one in the editor to see how it works "
               "and change it.")
    for row in (QUESTIONS[:2], QUESTIONS[2:]):
        for col, q in zip(st.columns(2, gap="medium"), row):
            with col.container(border=True, height="stretch"):
                st.html(f'<p class="kg-question">{q.question}</p><p class="kg-why">{q.why}</p>')
                result, _ = state.run_read(q.query)
                df = pd.DataFrame(result.rows, columns=result.columns)
                st.dataframe(df.head(5), hide_index=True, width="stretch")
                more = f"{len(df)} rows in total. " if len(df) > 5 else ""
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.caption(more)
                    if st.button("Open in editor", key=f"open-{q.key}", type="tertiary", icon=":material/code:"):
                        open_in_editor(q.query)

    ui.section("The company at a glance")
    left, right = st.columns(2, gap="large")
    with left:
        st.html('<p class="kg-question">People per department</p>')
        result, _ = state.run_read("""SELECT ?department (COUNT(?p) AS ?people) WHERE {
  ?p org:memberOf/rdfs:label ?department } GROUP BY ?department""")
        df = pd.DataFrame(result.rows, columns=result.columns).sort_values("people", ascending=False)
        charts.chart_with_table(df, charts.ranked_bars(df, "department", "people", KIND_BY_KEY["employee"].color, "People"),
                          "departments")
    with right:
        st.html('<p class="kg-question">Most common skills</p>')
        result, _ = state.run_read("""SELECT ?skill (COUNT(?p) AS ?people) WHERE {
  ?p ex:hasSkill/rdfs:label ?skill } GROUP BY ?skill ORDER BY DESC(?people) LIMIT 10""")
        df = pd.DataFrame(result.rows, columns=result.columns)
        charts.chart_with_table(df, charts.ranked_bars(df, "skill", "people", KIND_BY_KEY["skill"].color, "People"), "skills")

    ui.footer("Quillmoor and everyone in it are fictional. The data was generated once from a fixed seed, so every "
              "visitor starts from the same graph; your changes stay in your own browser session. "
              "Built with rdflib, Streamlit and vis-network.")
