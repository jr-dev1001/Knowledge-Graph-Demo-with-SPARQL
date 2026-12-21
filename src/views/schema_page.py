# src/views/schema_page.py
"""Schema: the kinds of thing in the graph and how they link, generated from the SHACL shapes."""
from html import escape

import pandas as pd
import streamlit as st

import state
import ui
from kg import DATA_FILE, ONTOLOGY_FILE, PREFIXES, SHAPES_FILE, counts
from schema import class_docs
from visualizer import schema_html


def _class_section(doc, count: int) -> str:
    rows = []
    for p in doc.properties:
        value = (f"{ui.glyph(p.target)}{escape(p.value)}" if p.target else escape(p.value))
        note = f"<small>{escape(p.note)}</small>" if p.note else ""
        rows.append(f"<tr><td><code>{escape(p.qname)}</code></td><td>{escape(p.label)}{note}</td>"
                    f"<td>{value}</td><td>{escape(p.cardinality)}</td></tr>")
    return f"""<section class="kg-class">
  <div class="kg-class-head"><h3>{ui.glyph(doc.kind)}{escape(doc.label)}</h3>
    <code>{escape(doc.qname)}</code><span>{count:,} in the graph</span></div>
  <p>{escape(doc.comment)}</p>
  <table class="kg-props"><thead><tr><th>Property</th><th>Meaning</th><th>Value</th><th>How many</th></tr></thead>
  <tbody>{''.join(rows)}</tbody></table>
</section>"""


def render() -> None:
    g = st.session_state.graph
    c = counts(g)
    ui.page_header("Schema", "Six kinds of thing and the links between them. The shapes below are checked "
                             "against the data, and they are what the plain-English feature reads to write queries.")
    diagram, side = st.columns([0.62, 0.38], gap="large")
    with diagram:
        with st.container(key="canvas"):
            st.iframe(state.remember(("schema-diagram",), lambda: schema_html(c)), height=480)
    with side:
        st.html('<p class="kg-question">Prefixes you can use</p>')
        st.dataframe(pd.DataFrame([{"prefix": f"{p}:", "namespace": str(ns)} for p, ns in PREFIXES.items()]),
                     hide_index=True, width="stretch")
        st.html('<p class="kg-question">Source files</p>')
        for label, path, mime in (("Data (Turtle)", DATA_FILE, "text/turtle"),
                                  ("Ontology (OWL)", ONTOLOGY_FILE, "text/turtle"),
                                  ("Shapes (SHACL)", SHAPES_FILE, "text/turtle")):
            st.download_button(f"{label}: {path.name}", path.read_bytes(), path.name, mime, key=f"dl-{path.name}",
                               icon=":material/download:", on_click="ignore", type="tertiary")
    for doc in class_docs():
        st.html(_class_section(doc, c.get(doc.kind.key, 0)))
